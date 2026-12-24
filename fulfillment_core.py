"""TZ009: owner confirmations, confirmed assistance and retained publications.

The old dreams_log remains intact. Legacy date/actor rows are not upgraded to
fictional owner confirmations. All new writes require a real owner session.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import shutil
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from psycopg2.extras import Json

MOSCOW = ZoneInfo('Europe/Moscow')
PUBLICATION_LOCK = 9009009
CONFIRMED_HELP = "l.source = 'owner_confirmed'"
ROOT = Path(__file__).resolve().parent

# The fulfillment photo is deliberately request-scoped.  It is never written
# to dreams_log: when a post is not created (declined, private or over quota),
# no photo file is created either.
FULFILLMENT_PHOTO_MAX_BYTES = 8 * 1024 * 1024
FULFILLMENT_PHOTO_DATA_URL_RE = re.compile(
    r"^data:(image/(?:jpeg|png|webp));base64,([A-Za-z0-9+/=]+)$",
    re.IGNORECASE,
)


def decode_fulfillment_photo(data_url):
    """Validate and decode one browser data URL without persisting it."""
    if not data_url:
        return None
    if not isinstance(data_url, str) or len(data_url) > 12_000_000:
        raise HTTPException(422, 'Фото слишком большое')
    match = FULFILLMENT_PHOTO_DATA_URL_RE.fullmatch(data_url.strip())
    if not match:
        raise HTTPException(422, 'Разрешены только JPG, PNG и WEBP')
    try:
        content = base64.b64decode(match.group(2), validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(422, 'Не удалось прочитать фото')
    if not content or len(content) > FULFILLMENT_PHOTO_MAX_BYTES:
        raise HTTPException(422, 'Фото должно быть не больше 8 МБ')
    mime = match.group(1).lower()
    if mime == 'image/jpeg':
        valid = content.startswith(b'\xff\xd8\xff')
        ext = '.jpg'
    elif mime == 'image/png':
        valid = content.startswith(b'\x89PNG\r\n\x1a\n')
        ext = '.png'
    else:
        valid = len(content) >= 12 and content[:4] == b'RIFF' and content[8:12] == b'WEBP'
        ext = '.webp'
    if not valid:
        raise HTTPException(422, 'Содержимое фото не соответствует его формату')
    return content, ext


def writes_enabled():
    return os.getenv('ISLAND_FULFILLMENT_WRITE', '1') != '0'


def require_writes():
    if not writes_enabled():
        raise HTTPException(503, 'Подтверждение временно недоступно. Данные сохранены.')


def require_active_schema(cur):
    # v503 must keep its full unique constraint until the code switch. New
    # outcome writes start only after the explicit activation has removed it.
    cur.execute("""SELECT EXISTS(SELECT 1 FROM pg_constraint
                   WHERE conrelid='feed_posts'::regclass
                   AND conname='feed_posts_user_id_post_type_post_date_key') AS pending""")
    if cur.fetchone()['pending']:
        raise HTTPException(503,'Обновление завершается. Повтори подтверждение через несколько секунд.')


def lock_dream(cur, dream_id, owner_id):
    cur.execute('SELECT * FROM dreams WHERE id=%s AND deleted_at IS NULL FOR UPDATE', (dream_id,))
    dream = cur.fetchone()
    if not dream or dream['user_id'] != owner_id:
        raise HTTPException(404, 'Мечта не найдена или вы не владелец')
    if dream.get('rule_code') == 'books_reading' and (dream.get('settings') or {}).get('library_mode'):
        raise HTTPException(409, 'Служебная Библиотека сохраняет действующую механику')
    return dream


def cancel_open_steps_after_fulfillment(cur, dream_id, cutoff):
    """Soft-cancel only today's and future unmarked steps.

    Historical rows and already marked rows remain intact.  The returned IDs
    are recorded in dream_status_events so the operation is auditable and can
    be reversed by a separately approved data operation if needed.
    """
    cur.execute(
        """UPDATE dreams_steps
           SET deleted = true
           WHERE dream_id = %s
             AND deadline >= %s
             AND NOT COALESCE(completed, false)
             AND NOT COALESCE(waived, false)
             AND NOT COALESCE(deleted, false)
           RETURNING id""",
        (dream_id, cutoff),
    )
    return [int(row["id"]) for row in cur.fetchall()]


def confirmed_count(cur, dream_id):
    """Number of confirmed fulfillment events for the personal ×N counter."""
    cur.execute("""SELECT count(*) AS n FROM dreams_log l JOIN dreams d ON d.id=l.dream_id
                   WHERE l.dream_id=%s AND (l.source='owner_confirmed' OR
                   (l.source='legacy' AND l.fulfilled_by_user_id=d.user_id))""", (dream_id,))
    return int(cur.fetchone()['n'])


def help_totals(cur, user_id):
    cur.execute(f'''SELECT count(DISTINCT l.dream_id) AS dreams,
                         count(DISTINCT l.owner_id) AS residents,
                         count(*) AS cases
                  FROM dream_fulfillment_helpers h
                  JOIN dreams_log l ON l.id=h.fulfillment_id
                  WHERE h.user_id=%s AND {CONFIRMED_HELP}''', (user_id,))
    row = cur.fetchone()
    return {key: int(row[key]) for key in ('dreams', 'residents', 'cases')}


def public_help_snapshot(cur, user_id):
    totals=help_totals(cur,user_id)
    return {key:totals[key] for key in ('dreams','residents')}


def confirm(cur, dream_id, owner_id, *, request_key, fulfilled_on, helpers, external_helpers=None, private_thanks, publish, external_help=False, repeat=False):
    require_writes()
    require_active_schema(cur)
    if fulfilled_on > datetime.now(MOSCOW).date():
        raise HTTPException(422, 'Дата исполнения не может быть в будущем')
    helpers = sorted(set(helpers))
    external_helpers = [str(name or '').strip() for name in (external_helpers or []) if str(name or '').strip()]
    if len(external_helpers) > 20 or any(len(name) > 120 for name in external_helpers):
        raise HTTPException(422, 'Слишком много внешних помощников или слишком длинное имя')
    # Manual names are deliberately stored as text only. Never resolve them
    # against users: registered helpers use helper_ids exclusively.
    external_help = bool(external_help or private_thanks.strip())
    if owner_id in helpers:
        raise HTTPException(422, 'Владелец не может быть собственным помощником')
    values = {'dream_id': dream_id, 'date': fulfilled_on.isoformat(), 'helpers': helpers,
              'external_helpers': external_helpers,
              'thanks': private_thanks.strip(), 'external_help': external_help, 'publish': bool(publish)}
    fingerprint = hashlib.sha256(json.dumps(values, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    # The same UUID can arrive concurrently even with a different dream_id.
    # Serialize that owner/request pair before checking its existing result.
    key_lock=int(hashlib.sha256(str(request_key).encode()).hexdigest()[:8],16) & 0x7fffffff
    cur.execute('SELECT pg_advisory_xact_lock(%s,%s)',(owner_id,key_lock))
    cur.execute('SELECT id,request_hash FROM dreams_log WHERE owner_id=%s AND request_key=%s', (owner_id,str(request_key)))
    old = cur.fetchone()
    if old:
        if old['request_hash'] != fingerprint:
            raise HTTPException(409, 'Этот запрос уже сохранён с другими данными')
        return {'fulfillment_id': old['id'], 'count': confirmed_count(cur,dream_id), 'already': True}
    dream = lock_dream(cur, dream_id, owner_id)
    # A dream may be confirmed only once. The dream row lock above serializes
    # concurrent requests even when clients generate different request_key
    # values; this check must therefore happen after acquiring that lock.
    cur.execute('''SELECT l.id
                   FROM dreams_log l
                   JOIN dreams d ON d.id=l.dream_id
                   WHERE l.dream_id=%s
                     AND (l.source='owner_confirmed' OR
                          (l.source='legacy' AND l.fulfilled_by_user_id=d.user_id))
                   ORDER BY l.confirmed_at NULLS FIRST, l.id
                   LIMIT 1''', (dream_id,))
    existing = cur.fetchone()
    if existing and not repeat:
        return {'fulfillment_id': existing['id'], 'count': confirmed_count(cur,dream_id), 'already': True}
    if repeat and not existing:
        raise HTTPException(409, 'Повторное исполнение доступно только для уже исполненной мечты')
    if helpers:
        cur.execute('SELECT id FROM users WHERE id=ANY(%s)', (helpers,))
        if {r['id'] for r in cur.fetchall()} != set(helpers):
            raise HTTPException(422, 'Помощник не найден')
    cur.execute('''INSERT INTO dreams_log(dream_id,date,fulfilled_by_user_id,owner_id,confirmed_at,
               request_key,request_hash,private_thanks,external_help,external_helpers,source)
               VALUES(%s,%s,%s,%s,clock_timestamp(),%s,%s,%s,%s,%s,'owner_confirmed') RETURNING id''',
            (dream_id,fulfilled_on,owner_id,owner_id,str(request_key),fingerprint,private_thanks.strip() or None,external_help,external_helpers or None))
    event_id = cur.fetchone()['id']
    for helper in helpers:
        cur.execute('INSERT INTO dream_fulfillment_helpers(fulfillment_id,user_id) VALUES(%s,%s)', (event_id,helper))
    cur.execute("SELECT id FROM dreams_statuses WHERE code='done'")
    done = cur.fetchone()['id']
    cur.execute('UPDATE dreams SET status_id=%s,updated_at=clock_timestamp() WHERE id=%s', (done,dream_id))
    cancelled_step_ids = cancel_open_steps_after_fulfillment(
        cur, dream_id, datetime.now(MOSCOW).date()
    )
    if cancelled_step_ids:
        cur.execute(
            '''INSERT INTO dream_status_events(
                   dream_id,user_id,previous_status,next_status,comment,cancelled_step_ids
               ) VALUES(%s,%s,%s,%s,%s,%s)''',
            (
                dream_id,
                owner_id,
                dream.get('status_id'),
                done,
                'Будущие шаги отменены при подтверждении исполнения мечты',
                cancelled_step_ids,
            ),
        )
    return {
        'fulfillment_id': event_id,
        'count': confirmed_count(cur,dream_id),
        'already': False,
        'cancelled_steps': len(cancelled_step_ids),
    }


def snapshot_photo(cur, post_id, dream_id, stored_path):
    # A publication owns its existing snapshot. Replacing the dream photo
    # later, or deleting the dream, must not replace the historical image.
    cur.execute('SELECT media_snapshot FROM feed_posts WHERE id=%s',(post_id,))
    post=cur.fetchone()
    existing=(post['media_snapshot'] or {}).get(str(dream_id)) if post else None
    if existing and existing.startswith('feed/'):
        saved=(ROOT/'private_media'/existing).resolve()
        if saved.is_relative_to((ROOT/'private_media').resolve()) and saved.is_file():
            return f'/feed/posts/{post_id}/photos/{dream_id}'
    raw = str(stored_path or '')
    if not raw.startswith('dreams/') or Path(raw).name != raw.split('/',1)[1]:
        return None
    source = ROOT/'private_media'/raw
    if not source.is_file() or source.is_symlink():
        return None
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    relative = f'feed/{digest}{source.suffix.lower()}'
    target = ROOT/'private_media'/relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        shutil.copyfile(source,target)
    cur.execute('''UPDATE feed_posts SET media_snapshot=jsonb_set(media_snapshot,ARRAY[%s],to_jsonb(%s::text))
                   WHERE id=%s''', (str(dream_id),relative,post_id))
    return f'/feed/posts/{post_id}/photos/{dream_id}'


def snapshot_uploaded_photo(cur, post_id, dream_id, data_url):
    """Create a publication-owned snapshot from a request-only photo."""
    decoded = decode_fulfillment_photo(data_url)
    if not decoded:
        return None
    content, ext = decoded
    digest = hashlib.sha256(content).hexdigest()
    relative = f'feed/{digest}{ext}'
    target = ROOT / 'private_media' / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        if not target.exists():
            target.write_bytes(content)
            created = True
        cur.execute('''UPDATE feed_posts SET media_snapshot=jsonb_set(media_snapshot,ARRAY[%s],to_jsonb(%s::text))
                       WHERE id=%s''', (str(dream_id), relative, post_id))
    except Exception:
        if created:
            target.unlink(missing_ok=True)
        raise
    return f'/feed/posts/{post_id}/photos/{dream_id}'


def snapshot_day_photo(cur, post_id, data_url):
    """Store the single optional photo of a published day post."""
    decoded = decode_fulfillment_photo(data_url)
    if not decoded:
        return None
    content, ext = decoded
    digest = hashlib.sha256(content).hexdigest()
    relative = f'feed/{digest}{ext}'
    target = ROOT / 'private_media' / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        if not target.exists():
            target.write_bytes(content)
            created = True
        cur.execute('''UPDATE feed_posts SET media_snapshot=jsonb_set(media_snapshot,ARRAY[%s],to_jsonb(%s::text))
                       WHERE id=%s''', ('day_photo', relative, post_id))
    except Exception:
        if created:
            target.unlink(missing_ok=True)
        raise
    return f'/feed/posts/{post_id}/day-photo'


def publication_day(cur):
    cur.execute("SELECT (clock_timestamp() AT TIME ZONE 'Europe/Moscow')::date AS day")
    return cur.fetchone()['day']


def publish_fulfillment(cur, event_id, owner_id, photo_data=None):
    """A fresh transaction: event is committed before publication is attempted.

    A single advisory lock serializes actual posts across owners and midnight.
    Recheck Moscow date after waiting. Failed INSERTs consume no quota.
    """
    require_writes()
    cur.execute('SELECT pg_advisory_xact_lock(%s)', (PUBLICATION_LOCK,))
    cur.execute('''SELECT l.*,d.dream,d.image_url,d.is_public,d.deleted_at
                   FROM dreams_log l JOIN dreams d ON d.id=l.dream_id
                   WHERE l.id=%s AND l.owner_id=%s AND l.source='owner_confirmed' FOR UPDATE OF d''', (event_id,owner_id))
    event = cur.fetchone()
    if not event:
        raise HTTPException(404,'Исполнение не найдено')
    cur.execute("SELECT id FROM feed_posts WHERE fulfillment_id=%s AND status='published'",(event_id,))
    previous = cur.fetchone()
    if previous:return {'status':'published','post_id':previous['id'],'already':True}
    if event['deleted_at'] or event['is_public'] is not True:
        return {'status':'not_published','reason':'private'}
    today = publication_day(cur)
    cur.execute("SELECT count(*) AS n FROM feed_posts WHERE post_type='fulfillment' AND status='published' AND post_date=%s",(today,))
    if cur.fetchone()['n'] >= 3:return {'status':'not_published','reason':'limit'}
    cur.execute("SELECT id FROM feed_posts WHERE fulfillment_dream_id=%s AND post_date=%s AND post_type='fulfillment'", (event['dream_id'],today))
    if cur.fetchone():return {'status':'not_published','reason':'dream_day_limit'}
    cur.execute('''SELECT u.id,u.name,u.surname,u.avatar_path FROM dream_fulfillment_helpers h
                   JOIN users u ON u.id=h.user_id WHERE h.fulfillment_id=%s ORDER BY u.id''',(event_id,))
    helpers = [{'id':h['id'],'name':' '.join(filter(None,[h['name'],h['surname']])),'avatar_path':h['avatar_path']} for h in cur.fetchall()]
    payload = {'dream_id':event['dream_id'],'title':event['dream'] or 'Мечта',
               'fulfilled_on':event['date'].isoformat(),'helpers':helpers,
               'help_snapshot':public_help_snapshot(cur,owner_id), 'image':'/assets/ui/showcase-dream-placeholder.png'}
    cur.execute('''INSERT INTO feed_posts(user_id,post_type,post_date,status,payload,fulfillment_id,fulfillment_dream_id,created_at)
                   VALUES(%s,'fulfillment',%s,'published',%s,%s,%s,clock_timestamp()) RETURNING id''',
                (owner_id,today,Json(payload),event_id,event['dream_id']))
    post_id=cur.fetchone()['id']
    if photo_data:
        snapshot_uploaded_photo(cur,post_id,event['dream_id'],photo_data)
    else:
        snapshot_photo(cur,post_id,event['dream_id'],event['image_url'])
    return {'status':'published','post_id':post_id,'already':False}


def fail(cur,dream_id,owner_id,*,comment,cancel_future):
    require_writes()
    require_active_schema(cur)
    dream=lock_dream(cur,dream_id,owner_id)
    if dream['status_id']==3 or confirmed_count(cur,dream_id):
        raise HTTPException(409,'Исполненную мечту нельзя перевести в «Не сбылась»')
    cur.execute("SELECT id FROM dreams_statuses WHERE code='failed'")
    failed=cur.fetchone()['id']
    if dream['status_id']==failed:return {'status':'failed','already':True,'cancelled':0}
    ids=[]
    if cancel_future:
        cur.execute('''UPDATE dreams_steps SET deleted=true WHERE dream_id=%s AND deadline>%s
                       AND NOT coalesce(completed,false) AND NOT coalesce(waived,false)
                       AND NOT coalesce(deleted,false) RETURNING id''', (dream_id,datetime.now(MOSCOW).date()))
        ids=[r['id'] for r in cur.fetchall()]
    cur.execute('UPDATE dreams SET status_id=%s,updated_at=clock_timestamp() WHERE id=%s',(failed,dream_id))
    cur.execute('''INSERT INTO dream_status_events(dream_id,user_id,previous_status,next_status,comment,cancelled_step_ids)
                   VALUES(%s,%s,%s,%s,%s,%s)''',(dream_id,owner_id,dream['status_id'],failed,comment.strip() or None,ids))
    return {'status':'failed','already':False,'cancelled':len(ids)}


def retain_and_delete(cur,dream,actor_id):
    """Retain only already-public representations. Do not resurrect private posts."""
    dream_id=dream['id']
    if dream.get('is_public') is True:
        cur.execute("SELECT id,post_type,payload FROM feed_posts WHERE status='published' ORDER BY id")
        for post in cur.fetchall():
            p=post['payload'] or {}
            involved=(p.get('dream_id')==dream_id or any(g.get('id',g.get('dream_id'))==dream_id for g in p.get('dreams',[])))
            if involved:
                snapshot_photo(cur,post['id'],dream_id,dream.get('image_url'))
                cur.execute('UPDATE feed_posts SET retained_dream_ids=array_append(retained_dream_ids,%s) WHERE id=%s AND NOT %s=ANY(retained_dream_ids)',(dream_id,post['id'],dream_id))
    cur.execute('UPDATE dreams SET deleted_at=clock_timestamp(),is_public=false,archived=true WHERE id=%s',(dream_id,))
    cur.execute('INSERT INTO dream_status_events(dream_id,user_id,previous_status) VALUES(%s,%s,%s)',(dream_id,actor_id,dream.get('status_id')))


# Канон PL-20261212-TASK6-04 (Кодекс): события журнала поштучно, включая
# повторные исполнения одной мечты. owner_confirmed + legacy, где автор
# записи = владелец мечты. Связи помощников и публикации не считаются.
CONFIRMED_FULFILLMENT_EVENT = (
    "(l.source = 'owner_confirmed' OR "
    "(l.source = 'legacy' AND l.fulfilled_by_user_id = d.user_id))"
)


def daily_count(cur, day):
    """Число уникальных мечт, подтверждённых за московский календарный день."""
    start = datetime.combine(day, time.min, MOSCOW)
    end = start + timedelta(days=1)
    cur.execute(
        f"""
        SELECT count(DISTINCT l.dream_id) AS n
        FROM dreams_log l
        JOIN dreams d ON d.id = l.dream_id
        WHERE {CONFIRMED_FULFILLMENT_EVENT}
          AND (
            (l.source = 'owner_confirmed' AND l.confirmed_at >= %s AND l.confirmed_at < %s)
            OR (l.source = 'legacy' AND l.date >= %s AND l.date < %s)
          )
        """,
        (start, end, day, day + timedelta(days=1)),
    )
    return int(cur.fetchone()['n'])


def total_event_count(cur, day=None):
    """Накопительное число уникальных подтверждённых мечт.

    Если day задан — строго до конца этого московского дня.
    """
    if day is None:
        cur.execute(
            f"""
            SELECT count(DISTINCT l.dream_id) AS n
            FROM dreams_log l
            JOIN dreams d ON d.id = l.dream_id
            WHERE {CONFIRMED_FULFILLMENT_EVENT}
            """
        )
    else:
        end = datetime.combine(day, time.min, MOSCOW) + timedelta(days=1)
        cur.execute(
            f"""
            SELECT count(DISTINCT l.dream_id) AS n
            FROM dreams_log l
            JOIN dreams d ON d.id = l.dream_id
            WHERE {CONFIRMED_FULFILLMENT_EVENT}
              AND (
                (l.source = 'owner_confirmed' AND l.confirmed_at < %s)
                OR (l.source = 'legacy' AND l.date < %s)
              )
            """,
            (end, day + timedelta(days=1)),
        )
    return int(cur.fetchone()['n'])


def total_unique_count(cur, day=None):
    """Совместимость со старыми вызовами: уникальный счётчик мечт."""
    return total_event_count(cur, day)

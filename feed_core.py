"""Лента Острова: свои публикации «День в пути» и «Достижение».

Чужие посты не отдаются: круг читателей в спецификации не задан.
Дата дня — календарный день Europe/Moscow.
"""
from __future__ import annotations

import os
import copy
from random import choice
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from psycopg2.extras import Json

from support_phrases import SUPPORT_PHRASES, PERSONAL_REACTIONS, REACTION_CATEGORY
import showcase_contacts

MOSCOW = ZoneInfo("Europe/Moscow")


def _fulfillment_core():
    """Ленивый импорт: ночной cron на host-venv не должен требовать FastAPI."""
    import fulfillment_core

    return fulfillment_core


def real_publish_enabled() -> bool:
    """Настоящие публикации закрыты, пока запуск не включён явно."""
    return os.getenv("FEED_REAL_PUBLISH", "").strip().lower() in {"1", "true", "yes", "on"}


def moscow_today():
    return datetime.now(MOSCOW).date()


JOURNEY_START = date(2026, 12, 1)
JOURNEY_RESIDENTS = frozenset({1, 17, 29})


def journey_day_number(cur, user_id, day, groups):
    """Номер дня по сохранённым явным отметкам открытых шагов до даты публикации."""
    if user_id not in JOURNEY_RESIDENTS or day < JOURNEY_START:
        return None
    if not any(step["completed"] for dream in groups for step in dream["steps"]):
        return None
    cur.execute(f"""
        SELECT count(DISTINCT s.deadline) AS n
        FROM dreams_steps s JOIN dreams d ON d.id = s.dream_id JOIN users u ON u.id = d.user_id
        WHERE d.user_id = %s AND d.is_public IS TRUE
          AND {showcase_contacts.has_contact_sql("u")}
          AND s.completed IS TRUE AND NOT COALESCE(s.deleted, FALSE)
          AND s.deadline BETWEEN %s AND %s
    """, (user_id, JOURNEY_START, day))
    return cur.fetchone()["n"] or None


def ensure_feed_posts(cur) -> None:
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS feed_posts (
            id BIGSERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            post_type TEXT NOT NULL CHECK (post_type IN ('day', 'achievement')),
            post_date DATE NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('published', 'declined')),
            payload JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (user_id, post_type, post_date)
        )
        """
    )
    cur.execute(
        f"""
        CREATE TABLE IF NOT EXISTS feed_day_activity (
            id BIGSERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            marked_day DATE NOT NULL,
            activity_day DATE NOT NULL,
            completed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            source TEXT NOT NULL DEFAULT 'step_mark',
            UNIQUE (user_id, activity_day)
        )
        """
    )


def record_day_activity_if_complete(cur, user_id: int, marked_day) -> bool:
    """Record a durable completion event after an explicit mark is saved.

    The event date is the actual Moscow calendar date of the request, while
    ``marked_day`` remains the date the resident completed.  A unique key makes
    repeated updates and completing several days in one day idempotent.
    """
    cur.execute(
        f"""
        SELECT COUNT(*) AS total,
               COUNT(*) FILTER (WHERE s.completed IS TRUE OR s.waived IS TRUE) AS marked
        FROM dreams d
        JOIN dreams_steps s ON s.dream_id = d.id
        JOIN users u ON u.id = d.user_id
        WHERE d.user_id = %s
          AND d.is_public IS TRUE
          AND {showcase_contacts.has_contact_sql("u")}
          AND COALESCE(d.archived, false) = false
          AND COALESCE(s.deleted, false) = false
          AND s.deadline = %s
          AND {PUBLISHABLE_STEP}
        """,
        (user_id, marked_day),
    )
    row = cur.fetchone()
    total = int(row["total"] if isinstance(row, dict) else row[0])
    marked = int(row["marked"] if isinstance(row, dict) else row[1])
    if total == 0 or marked != total:
        return False
    cur.execute(
        """
        INSERT INTO feed_day_activity (user_id, marked_day, activity_day, completed_at)
        VALUES (%s, %s, (NOW() AT TIME ZONE 'Europe/Moscow')::date, NOW())
        ON CONFLICT (user_id, activity_day) DO NOTHING
        """,
        (user_id, marked_day),
    )
    return cur.rowcount > 0


def activity_resident_count(cur, day) -> int:
    """Unique residents who completed any day during the Moscow calendar date."""
    cur.execute(
        """
        SELECT COUNT(*) AS n
        FROM (
            SELECT user_id
            FROM feed_day_activity
            WHERE activity_day = %s
            UNION
            SELECT user_id
            FROM feed_posts
            WHERE post_type = 'day'
              AND status IN ('published', 'declined')
              AND (created_at AT TIME ZONE 'Europe/Moscow')::date = %s
        ) activity
        """,
        (day, day),
    )
    row = cur.fetchone()
    return int(row["n"] if isinstance(row, dict) else row[0])


def _num(value):
    if value is None:
        return None
    return float(value)


def _percent(initial, new, target):
    """Доля пути на момент публикации. Позже цель мечты этот снимок не меняет."""
    if initial is None or new is None or target is None:
        return None
    span = target - initial
    if span == 0:
        return None
    return int(round((new - initial) / span * 100))


BEACH_AUTHOR_ID = 1
BEACH_REACTOR_ID = 190


def reaction_allowed(post_type: str, reaction: str, *, single_personal: bool = False) -> bool:
    if post_type == "news":
        return reaction in PERSONAL_REACTIONS if single_personal else reaction == "together"
    if post_type in {"day", "achievement", "fulfillment"}:
        return reaction in PERSONAL_REACTIONS
    return False


# Новая публикация учитывает библиотечное действие, только пока для него есть активная книга.
# Снимки прежних публикаций и исторический номер дня читаются по прежним правилам.
PUBLISHABLE_STEP = """(
    to_jsonb(s)->>'reading_step' IS NULL OR EXISTS (
        SELECT 1 FROM dream_books b
        WHERE b.dream_id = d.id
          AND b.status = CASE to_jsonb(s)->'reading_step'->>'action'
                         WHEN 'read' THEN 'reading' WHEN 'listen' THEN 'listening' END
    )
)"""


def day_groups(cur, user_id: int, day, *, include_diary_comments=False, comment_cutoff=None) -> list:
    cur.execute(
        f"""
        SELECT d.id AS dream_id, d.dream AS title, s.title AS step_title,
               s.completed, s.waived, diary.event_type, diary.message
        FROM dreams d
        JOIN dreams_steps s ON s.dream_id = d.id
        JOIN users u ON u.id = d.user_id
        LEFT JOIN LATERAL (
            SELECT e.event_type, e.message
            FROM dreams_steps_events e
            WHERE %s AND s.waived AND NOT s.completed
              AND e.user_id = d.user_id AND e.dream_id = d.id AND e.step_id = s.id
              AND e.event_type IN ('waived', 'waived_cleared')
              AND e.created_at >= (%s::date::timestamp AT TIME ZONE 'Europe/Moscow')
              AND e.created_at < ((%s::date + 2)::timestamp AT TIME ZONE 'Europe/Moscow')
              AND e.created_at <= COALESCE(%s::timestamptz, NOW())
            ORDER BY e.created_at DESC, e.id DESC
            LIMIT 1
        ) diary ON true
        WHERE d.user_id = %s
          AND d.is_public IS TRUE
          AND {showcase_contacts.has_contact_sql("u")}
          AND COALESCE(d.archived, false) = false
          AND COALESCE(s.deleted, false) = false
          AND s.deadline = %s
          AND {PUBLISHABLE_STEP}
        ORDER BY d.id, s.id
        """,
        (include_diary_comments, day, day, comment_cutoff, user_id, day),
    )
    groups = []
    index = {}
    for row in cur.fetchall():
        dream_id = row["dream_id"]
        if dream_id not in index:
            index[dream_id] = {"id": dream_id, "title": (row["title"] or "").strip() or "Мечта", "steps": []}
            groups.append(index[dream_id])
        step = {
            "title": (row["step_title"] or "").strip() or "Шаг",
            "completed": bool(row["completed"]),
            "waived": bool(row["waived"]),
        }
        if row["event_type"] == "waived" and (row["message"] or "").strip():
            step["waiver_comment"] = row["message"].strip()
        index[dream_id]["steps"].append(step)
    return groups


def day_is_explicit(groups: list) -> bool:
    """Каждый открытый шаг дня явно выполнен или явно не выполнен."""
    steps = [step for dream in groups for step in dream["steps"]]
    return bool(steps) and all(step["completed"] or step["waived"] for step in steps)


def day_completion_groups(cur, user_id: int, day) -> list:
    """Steps that must be explicitly marked before offering a day post.

    Public report groups intentionally remain unchanged.  The owner-visible
    private library dream is the one exception for the completion gate: its
    active companion step is rendered in the owner's Steps section and must
    therefore block the offer while it is unmarked, even though it must not be
    copied into a public post payload.
    """
    cur.execute(
        f"""
        SELECT d.id AS dream_id, d.dream AS title, s.title AS step_title,
               s.completed, s.waived
        FROM dreams d
        JOIN dreams_steps s ON s.dream_id = d.id
        JOIN users u ON u.id = d.user_id
        WHERE d.user_id = %s
          AND (
              (d.is_public IS TRUE
               AND {showcase_contacts.has_contact_sql("u")})
              OR (
                  d.rule_code = 'books_reading'
                  AND COALESCE(d.settings, '{{}}'::jsonb) @> '{{"library_mode": true}}'::jsonb
              )
          )
          AND COALESCE(d.archived, false) = false
          AND COALESCE(s.deleted, false) = false
          AND s.deadline = %s
          AND {PUBLISHABLE_STEP}
        ORDER BY d.id, s.id
        """,
        (user_id, day),
    )
    groups = []
    index = {}
    for row in cur.fetchall():
        dream_id = row["dream_id"]
        if dream_id not in index:
            index[dream_id] = {"id": dream_id, "title": (row["title"] or "").strip() or "Мечта", "steps": []}
            groups.append(index[dream_id])
        index[dream_id]["steps"].append({
            "title": (row["step_title"] or "").strip() or "Шаг",
            "completed": bool(row["completed"]),
            "waived": bool(row["waived"]),
        })
    return groups


def _existing(cur, user_id: int, post_type: str, day):
    cur.execute(
        """
        SELECT id, status FROM feed_posts
        WHERE user_id = %s AND post_type = %s AND post_date = %s
        """,
        (user_id, post_type, day),
    )
    return cur.fetchone()


def day_offer(cur, user_id: int, day=None) -> dict:
    day = day or moscow_today()
    groups = day_groups(cur, user_id, day)
    completion_groups = day_completion_groups(cur, user_id, day)
    preview_groups = copy.deepcopy(groups)
    ids = [int(group["id"]) for group in preview_groups if group.get("id") is not None]
    if ids:
        cur.execute("SELECT id, image_url FROM dreams WHERE id = ANY(%s)", (ids,))
        available = {int(row["id"]): bool((row.get("image_url") or "").strip()) for row in cur.fetchall()}
        for group in preview_groups:
            if available.get(int(group["id"]), False):
                group["photo_url"] = f"/dreams/{int(group['id'])}/photo"
    existing = _existing(cur, user_id, "day", day)
    return {
        "ask": bool(groups) and day_is_explicit(completion_groups) and existing is None,
        "date": day.isoformat(),
        "preview": {"dreams": preview_groups},
    }


def decide_day(cur, user_id: int, publish: bool, day=None, *, include_diary_comments=False, photos=None, photo=None) -> dict:
    if not real_publish_enabled():
        return {"ok": False, "reason": "not_launched"}
    day = day or moscow_today()
    groups = day_groups(cur, user_id, day, include_diary_comments=publish and include_diary_comments)
    if not groups:
        return {"ok": False, "reason": "no_steps"}
    existing = _existing(cur, user_id, "day", day)
    if existing:
        return {"ok": True, "already": True, "status": existing["status"]}
    if not day_is_explicit(groups):
        return {"ok": False, "reason": "unmarked_steps"}
    # ``photo`` is retained only as a compatibility guard for old callers. It
    # is never persisted as a day-level image; new callers must send ``photos``.
    if photo is not None and photos is None:
        return {"ok": False, "reason": "photo_format_changed"}
    selected_photos = {}
    for raw_dream_id, data_url in (photos or {}).items():
        try:
            dream_id = int(raw_dream_id)
        except (TypeError, ValueError):
            return {"ok": False, "reason": "invalid_photo_dream"}
        if not data_url:
            continue
        selected_photos[dream_id] = data_url
    group_ids = {int(group["id"]) for group in groups}
    if set(selected_photos) - group_ids:
        return {"ok": False, "reason": "invalid_photo_dream"}
    if publish:
        for data_url in selected_photos.values():
            _fulfillment_core().decode_fulfillment_photo(data_url)
    status = "published" if publish else "declined"
    payload_groups = with_island_activity(cur, user_id, groups, day) if publish else groups
    payload = {"dreams": payload_groups}
    if publish:
        if hasattr(cur, 'connection'):
            payload['help_snapshot'] = _fulfillment_core().public_help_snapshot(cur,user_id)
        journey_number = journey_day_number(cur, user_id, day, groups)
        if journey_number is not None:
            payload["journey_day_number"] = journey_number
    cur.execute(
        """
        INSERT INTO feed_posts (user_id, post_type, post_date, status, payload)
        VALUES (%s, 'day', %s, %s, %s)
        ON CONFLICT (user_id, post_type, post_date) WHERE post_type <> 'fulfillment' DO NOTHING
        RETURNING id, status
        """,
        (user_id, day, status, Json(payload)),
    )
    row = cur.fetchone()
    if not row:
        again = _existing(cur, user_id, "day", day)
        return {"ok": True, "already": True, "status": again["status"] if again else status}
    if publish and hasattr(cur, 'connection'):
        for group in groups:
            cur.execute('SELECT image_url FROM dreams WHERE id=%s',(group['id'],))
            source=cur.fetchone()
            if source: _fulfillment_core().snapshot_photo(cur,row['id'],group['id'],source['image_url'])
        for dream_id, data_url in selected_photos.items():
            _fulfillment_core().snapshot_uploaded_photo(cur, row['id'], dream_id, data_url)
    return {"ok": True, "already": False, "status": row["status"], "id": row["id"]}


def publish_due_day_posts(cur, day=None) -> dict:
    """В 23:59 публикуется только коллективный итог."""
    if not real_publish_enabled():
        return {"personal": 0, "collective": "skipped"}
    day = day or moscow_today()
    collective = publish_collective_day(cur, day)
    return {"personal": 0, "collective": collective}


COLLECTIVE_AUTHOR = "Остров"
COLLECTIVE_KIND = "Новости Острова"
VICTORY_IMAGE = "/assets/ui/feed-day-victory.png"
PARTIAL_IMAGE = "/assets/ui/feed-day-partial.png"
VICTORY_SUBTITLE = (
    "Все жители отметили свои запланированные открытые шаги. "
    "Это наша общая победа!"
)
PARTIAL_SUBTITLE = (
    "Отличный результат! Мы двигаемся, поддерживаем друг друга "
    "и продолжаем делать мечты ближе."
)


def with_island_activity(cur, user_id: int, groups: list, day) -> list:
    from resident_activity import with_island_activity as attach

    return attach(cur, user_id, groups, day)


def residents_after_iz(count: int) -> str:
    """Форма после «из N»: 1 жителя, 2 жителей, 11 жителей, 21 жителя."""
    number = abs(int(count))
    if number % 10 == 1 and number % 100 != 11:
        return "жителя"
    return "жителей"


def marked_day_verb(count: int) -> str:
    """1 отметил, 0 и 2 отметили, 11 отметили, 21 отметил."""
    number = abs(int(count))
    if number % 10 == 1 and number % 100 != 11:
        return "отметил"
    return "отметили"


def partial_day_title(fact: int, plan: int) -> str:
    return (
        f"Сегодня {fact} из {plan} {residents_after_iz(plan)} "
        f"{marked_day_verb(fact)} свой день!"
    )


def collective_slug(day) -> str:
    return f"island-day-{day.isoformat()}"


def summarize_open_day(rows) -> dict | None:
    """Снимок открытых шагов даты. Пустой набор — не победа и не частичный итог."""
    by_user = {}
    dreams = set()
    steps_done = 0
    steps_total = 0
    for row in rows:
        user_id = int(row["user_id"])
        dreams.add(int(row["dream_id"]))
        completed = bool(row["completed"])
        waived = bool(row["waived"])
        steps_total += 1
        if completed:
            steps_done += 1
        by_user.setdefault(user_id, []).append(completed or waived)
    plan = len(by_user)
    if plan == 0:
        return None
    fact = sum(1 for marks in by_user.values() if marks and all(marks))
    victory = fact == plan
    if victory:
        title = "Сегодня на Острове праздник!"
        subtitle = VICTORY_SUBTITLE
        image = VICTORY_IMAGE
        mode = "victory"
    else:
        title = partial_day_title(fact, plan)
        subtitle = PARTIAL_SUBTITLE
        image = PARTIAL_IMAGE
        mode = "partial"
    return {
        "mode": mode,
        "title": title,
        "subtitle": subtitle,
        "participants_done": fact,
        "participants_total": plan,
        "dreams": len(dreams),
        "steps_done": steps_done,
        "steps_total": steps_total,
        "image": image,
    }


def _collective_rows(cur, day):
    cur.execute(
        f"""
        SELECT d.user_id, d.id AS dream_id, s.completed, s.waived
        FROM dreams d
        JOIN users u ON u.id = d.user_id
        JOIN dreams_steps s ON s.dream_id = d.id
        WHERE d.is_public IS TRUE
          AND {showcase_contacts.has_contact_sql("u")}
          AND COALESCE(d.archived, false) = false
          AND COALESCE(s.deleted, false) = false
          AND s.deadline = %s
          AND {PUBLISHABLE_STEP}
        """,
        (day,),
    )
    return cur.fetchall()


def publish_collective_day(cur, day=None) -> str:
    """Один обезличенный итог даты. Повтор и пустой план новую строку не пишут.

    Сбой запроса откатывается до точки входа и итог не публикует.
    Отказ от личной карточки на этот снимок не влияет: в запрос входят шаги, не посты.
    """
    if not real_publish_enabled():
        return "skipped"
    day = day or moscow_today()
    cur.execute("SAVEPOINT feed_collective_day")
    try:
        calendar_summary = summarize_open_day(_collective_rows(cur, day))
        # The calendar-day step metric remains in the payload for audit and
        # compatibility, while the headline counts residents who actually
        # completed any marked day during this Moscow date.  Personal
        # published/declined posts are a reliable historical source; new
        # completions are recorded in feed_day_activity independently.
        activity_count = None
        if hasattr(cur, "connection"):
            activity_count = activity_resident_count(cur, day)
        summary = calendar_summary or {
            "mode": "partial",
            "title": partial_day_title(activity_count or 0, activity_count or 0),
            "subtitle": PARTIAL_SUBTITLE,
            "participants_done": 0,
            "participants_total": 0,
            "dreams": 0,
            "steps_done": 0,
            "steps_total": 0,
            "image": PARTIAL_IMAGE,
        }
        calendar_done = summary["participants_done"]
        calendar_total = summary["participants_total"]
        if activity_count is not None:
            summary["calendar_participants_done"] = calendar_done
            summary["calendar_participants_total"] = calendar_total
            summary["activity_residents"] = activity_count
            summary["participants_done"] = activity_count
            summary["participants_total"] = max(calendar_total, activity_count)
            if activity_count == summary["participants_total"] and activity_count > 0:
                summary.update(
                    mode="victory",
                    title="Сегодня на Острове праздник!",
                    subtitle=VICTORY_SUBTITLE,
                    image=VICTORY_IMAGE,
                )
            else:
                summary.update(
                    mode="partial",
                    title=partial_day_title(activity_count, summary["participants_total"]),
                    subtitle=PARTIAL_SUBTITLE,
                    image=PARTIAL_IMAGE,
                )
        if hasattr(cur, 'connection'):
            fulfillment = _fulfillment_core()
            summary['fulfilled_dreams'] = fulfillment.daily_count(cur, day)
            total_fn = getattr(fulfillment, 'total_event_count', None) or fulfillment.total_unique_count
            summary['fulfilled_dreams_total'] = total_fn(cur, day)
        else:
            summary['fulfilled_dreams'] = 0
            summary['fulfilled_dreams_total'] = 0
        slug = collective_slug(day)
        cur.execute(
            """
            SELECT id FROM feed_posts
            WHERE post_type = 'news' AND payload->>'slug' = %s
            """,
            (slug,),
        )
        if cur.fetchone():
            cur.execute("RELEASE SAVEPOINT feed_collective_day")
            return "already"
        cur.execute(
            """
            SELECT COUNT(*) AS residents_total,
                   COUNT(*) FILTER (
                       WHERE created_at > statement_timestamp() - INTERVAL '24 hours'
                         AND created_at <= statement_timestamp()
                   ) AS residents_new_24h,
                   (SELECT COUNT(*) FROM dreams WHERE deleted_at IS NULL) AS dreams_total,
                   (
                       SELECT (payload->'collective'->>'dreams_total')::bigint
                       FROM feed_posts
                       WHERE post_type = 'news' AND status = 'published'
                         AND post_date < %s
                         AND payload->>'slug' = 'island-day-' || to_char(post_date, 'YYYY-MM-DD')
                         AND jsonb_typeof(payload->'collective'->'dreams_total') = 'number'
                       ORDER BY post_date DESC, id DESC LIMIT 1
                   ) AS previous_dreams_total
            FROM users
            """,
            (day,),
        )
        summary.update(cur.fetchone())
        previous_total = summary.pop("previous_dreams_total")
        if previous_total is not None:
            summary["dreams_delta"] = summary["dreams_total"] - previous_total
        payload = {
            "slug": slug,
            "author": COLLECTIVE_AUTHOR,
            "kind": COLLECTIVE_KIND,
            "image": summary["image"],
            "collective": summary,
        }
        cur.execute("SAVEPOINT feed_collective_insert")
        try:
            cur.execute(
                """
                INSERT INTO feed_posts (user_id, post_type, post_date, status, payload)
                VALUES (NULL, 'news', %s, 'published', %s)
                RETURNING id
                """,
                (day, Json(payload)),
            )
            cur.fetchone()
            cur.execute("RELEASE SAVEPOINT feed_collective_insert")
        except Exception:
            cur.execute("ROLLBACK TO SAVEPOINT feed_collective_insert")
            cur.execute(
                """
                SELECT id FROM feed_posts
                WHERE post_type = 'news' AND payload->>'slug' = %s
                """,
                (slug,),
            )
            if not cur.fetchone():
                raise
            cur.execute("RELEASE SAVEPOINT feed_collective_day")
            return "already"
        cur.execute("RELEASE SAVEPOINT feed_collective_day")
        return "created"
    except Exception:
        cur.execute("ROLLBACK TO SAVEPOINT feed_collective_day")
        return "failed"


def achievement_allowed(cur, user_id: int, dream_id: int, old_value, new_value) -> tuple:
    cur.execute(
        """
        SELECT user_id, dream, measure_unit, measure_initial, measure_target
        FROM dreams WHERE id = %s
        """,
        (dream_id,),
    )
    dream = cur.fetchone()
    if not dream or int(dream["user_id"]) != int(user_id):
        return False, "not_owner", None
    cur.execute(
        """
        SELECT old_value, new_value, unit
        FROM dream_measure_log
        WHERE dream_id = %s
        ORDER BY id DESC
        LIMIT 1
        """,
        (dream_id,),
    )
    log = cur.fetchone()
    if not log:
        return False, "no_change", None
    if _num(log["old_value"]) != _num(old_value) or _num(log["new_value"]) != _num(new_value):
        return False, "mismatch", None
    existing = _existing(cur, user_id, "achievement", moscow_today())
    if existing and existing["status"] == "published":
        return False, "day_full", None
    payload = {
        "dream_id": dream_id,
        "title": (dream["dream"] or "").strip() or "Мечта",
        "old": _num(log["old_value"]),
        "new": _num(log["new_value"]),
        "unit": log["unit"] or dream["measure_unit"] or "",
        "initial": _num(dream.get("measure_initial")),
        "target": _num(dream.get("measure_target")),
    }
    payload["delta"] = None if payload["old"] is None else payload["new"] - payload["old"]
    payload["percent"] = _percent(payload["initial"], payload["new"], payload["target"])
    return True, "ok", payload


def publish_achievement(cur, user_id: int, dream_id: int, old_value, new_value) -> dict:
    if not real_publish_enabled():
        return {"ok": False, "reason": "not_launched"}
    ok, reason, payload = achievement_allowed(cur, user_id, dream_id, old_value, new_value)
    if not ok:
        return {"ok": False, "reason": reason}
    day = moscow_today()
    cur.execute(
        """
        INSERT INTO feed_posts (user_id, post_type, post_date, status, payload)
        VALUES (%s, 'achievement', %s, 'published', %s)
        ON CONFLICT (user_id, post_type, post_date) WHERE post_type <> 'fulfillment' DO NOTHING
        RETURNING id
        """,
        (user_id, day, Json(payload)),
    )
    row = cur.fetchone()
    if not row:
        return {"ok": False, "reason": "day_full"}
    return {"ok": True, "id": row["id"]}


def list_own_posts(cur, user_id: int) -> list:
    cur.execute(
        """
        SELECT f.id, f.post_type, f.post_date, f.payload, f.created_at,
               u.name, u.surname
        FROM feed_posts f
        JOIN users u ON u.id = f.user_id
        WHERE f.user_id = %s AND f.status = 'published'
        ORDER BY f.created_at DESC, f.id DESC
        """,
        (user_id,),
    )
    posts = []
    for row in cur.fetchall():
        name = " ".join(part for part in ((row.get("name") or "").strip(), (row.get("surname") or "").strip()) if part) or "Участник"
        created = row["created_at"]
        posts.append({
            "id": row["id"],
            "type": row["post_type"],
            "date": row["post_date"].isoformat(),
            "created_at": created.isoformat() if created else None,
            "author": name,
            "payload": row["payload"] or {},
        })
        return posts


WELCOME_SLUG = "welcome-2026-12-01"
WELCOME_AUTHOR = "Творцы мечты"
WELCOME_IMAGE = "/assets/ui/feed-welcome-2026-12-01.png"
_WELCOME_TEXT = Path(__file__).resolve().parent / "data" / "feed_welcome_2026-12-01.txt"


def prepare_real_feed(cur) -> None:
    """Расширяет уже существующую ленту под одну служебную новость. Общий шлюз не открывает."""
    if hasattr(cur, 'connection'):
        cur.execute("""SELECT EXISTS(SELECT 1 FROM pg_attribute
                       WHERE attrelid=to_regclass('feed_posts')
                         AND attname='retained_dream_ids' AND NOT attisdropped) AS ready""")
        if cur.fetchone()['ready']:
            # TZ009 expansion is transactional and already prepared the feed.
            # Repeating ALTERs in reads deadlocks with unread-reaction queries.
            return
    ensure_feed_posts(cur)
    cur.execute("ALTER TABLE feed_posts DROP CONSTRAINT IF EXISTS feed_posts_post_type_check")
    cur.execute(
        """
        ALTER TABLE feed_posts ADD CONSTRAINT feed_posts_post_type_check
            CHECK (post_type IN ('day', 'achievement', 'news', 'fulfillment'))
        """
    )
    cur.execute("ALTER TABLE feed_posts ALTER COLUMN user_id DROP NOT NULL")
    cur.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS feed_posts_one_welcome
            ON feed_posts ((payload->>'slug'))
            WHERE post_type = 'news' AND payload->>'slug' IS NOT NULL
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS feed_reactions (
            id BIGSERIAL PRIMARY KEY,
            post_id BIGINT NOT NULL REFERENCES feed_posts(id) ON DELETE CASCADE,
            viewer_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            reaction TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            support_phrase TEXT,
            support_read_at TIMESTAMPTZ,
            UNIQUE (post_id, viewer_id, reaction)
        )
        """
    )
    cur.execute(
        """
        SELECT conname FROM pg_constraint
        WHERE conrelid = 'feed_reactions'::regclass AND contype = 'c'
        """
    )
    for row in cur.fetchall():
        name = row["conname"]
        if name.replace("_", "").isalnum():
            cur.execute(f"ALTER TABLE feed_reactions DROP CONSTRAINT IF EXISTS {name}")
    cur.execute(
        """
        ALTER TABLE feed_reactions ADD CONSTRAINT feed_reactions_reaction_check
            CHECK (reaction IN ('together', 'proud', 'believe', 'with_you', 'support', 'admire', 'joy', 'inspired', 'hug', 'gather', 'act', 'push', 'continue', 'risk', 'dare', 'breakthrough'))
        """
    )


def redact_post(post_type: str, payload: dict, public_ids: set):
    """Убирает из ответа закрытые мечты. Новость Острова мечты не содержит."""
    payload = dict(payload or {})
    if post_type == "news":
        visible = {
            "slug": payload.get("slug") or "",
            "author": payload.get("author") or WELCOME_AUTHOR,
            "kind": payload.get("kind") or "Новость Острова",
            "text": payload.get("text") or "",
            "image": payload.get("image") or "",
        }
        collective = payload.get("collective")
        if isinstance(collective, dict):
            visible["collective"] = {
                "mode": collective.get("mode") if collective.get("mode") in {"victory", "partial"} else "partial",
                "title": str(collective.get("title") or ""),
                "subtitle": str(collective.get("subtitle") or ""),
                "participants_done": int(collective.get("participants_done") or 0),
                "participants_total": int(collective.get("participants_total") or 0),
                "dreams": int(collective.get("dreams") or 0),
                "steps_done": int(collective.get("steps_done") or 0),
                "steps_total": int(collective.get("steps_total") or 0),
            }
            for key in ("residents_total", "residents_new_24h", "dreams_total", "fulfilled_dreams", "fulfilled_dreams_total"):
                if type(collective.get(key)) is int and collective[key] >= 0:
                    visible["collective"][key] = collective[key]
            if "dreams_total" in visible["collective"] and type(collective.get("dreams_delta")) is int:
                visible["collective"]["dreams_delta"] = collective["dreams_delta"]
        if payload.get("carousel") and isinstance(payload.get("slides"), list):
            slides = []
            for slide in payload["slides"]:
                if not isinstance(slide, dict) or not slide.get("image"):
                    continue
                item = {"image": str(slide["image"])}
                if slide.get("caption"):
                    item["caption"] = str(slide["caption"])
                if slide.get("link_url"):
                    item["link_url"] = str(slide["link_url"])
                if slide.get("link_label"):
                    item["link_label"] = str(slide["link_label"])
                slides.append(item)
            if slides:
                visible["carousel"] = True
                visible["slides"] = slides
        if payload.get("single_image"):
            visible["single_image"] = str(payload["single_image"])
            visible["single_personal"] = True
        return visible
    if post_type in {"achievement","fulfillment"}:
        dream_id = payload.get("dream_id")
        if dream_id is None or int(dream_id) not in public_ids:
            return None
        return payload
    if post_type == "day":
        dreams = []
        for dream in payload.get("dreams") or []:
            dream_id = dream.get("id", dream.get("dream_id"))
            if dream_id is None or int(dream_id) not in public_ids:
                continue
            dreams.append(dream)
        if not dreams:
            return None
        cleaned = dict(payload)
        cleaned["dreams"] = dreams
        return cleaned
    return None


def _public_ids(cur, ids: set) -> set:
    if not ids:
        return set()
    cur.execute(
        """
        SELECT id FROM dreams
        WHERE id = ANY(%s)
          AND is_public IS TRUE
          AND COALESCE(archived, false) = false
        """,
        (list(ids),),
    )
    return {int(row["id"]) for row in cur.fetchall()}


def _live_help_snapshots(cur, user_ids: set[int]) -> dict[int, dict[str, int]]:
    """Current confirmed-help totals for authors, independent of old payloads."""
    if not user_ids:
        return {}
    cur.execute(
        f"""
        SELECT u.id AS user_id,
               count(DISTINCT l.dream_id) AS dreams,
               count(DISTINCT l.owner_id) AS residents
        FROM users u
        LEFT JOIN dream_fulfillment_helpers h ON h.user_id = u.id
        LEFT JOIN dreams_log l ON l.id = h.fulfillment_id
             AND {_fulfillment_core().CONFIRMED_HELP}
        WHERE u.id = ANY(%s)
        GROUP BY u.id
        """,
        (list(user_ids),),
    )
    return {
        int(row["user_id"]): {
            "dreams": int(row["dreams"]),
            "residents": int(row["residents"]),
        }
        for row in cur.fetchall()
    }


def list_visible_posts(cur, viewer_id: int | None, *, public=False, post_id=None, before=None, after=None, paginated=False) -> list:
    """Опубликованные посты для любого вошедшего. Закрытые мечты в ответ не попадают."""
    if not public:
        prepare_real_feed(cur)
    selection = ""
    params = ()
    if public or paginated:
        if post_id is not None:
            selection = " AND f.id = %s"
            params = (post_id,)
        elif before is not None:
            if paginated and not public:
                selection = " AND (f.created_at, f.id) < (SELECT created_at, id FROM feed_posts WHERE id = %s)"
            else:
                selection = " AND f.id < %s"
            params = (before,)
        elif after is not None:
            if paginated and not public:
                selection = " AND (f.created_at, f.id) > (SELECT created_at, id FROM feed_posts WHERE id = %s)"
            else:
                selection = " AND f.id > %s"
            params = (after,)
    if public:
        ordering = " ORDER BY f.id ASC LIMIT 40" if after is not None else " ORDER BY f.id DESC LIMIT 40"
    elif paginated:
        ordering = " ORDER BY f.created_at DESC, f.id DESC LIMIT 40"
    else:
        ordering = " ORDER BY f.created_at DESC, f.id DESC"
    contact_predicate = showcase_contacts.has_contact_sql("u")
    cur.execute(
        f"""
        SELECT f.id, f.user_id, f.post_type, f.post_date, f.payload, f.created_at, f.retained_dream_ids, f.media_snapshot,
               u.name, u.surname, u.avatar_path,
               CASE WHEN u.id IS NOT NULL THEN {contact_predicate} ELSE FALSE END AS author_has_contact
        FROM feed_posts f
        LEFT JOIN users u ON u.id = f.user_id
        WHERE f.status = 'published'
        """ + selection + ordering,
        params,
    )
    rows = cur.fetchall()
    live_help = _live_help_snapshots(cur, {int(row["user_id"]) for row in rows if row["user_id"]})
    wanted = set()
    for row in rows:
        payload = row["payload"] or {}
        if row["post_type"] in {"achievement","fulfillment"} and payload.get("dream_id") is not None:
            wanted.add(int(payload["dream_id"]))
        if row["post_type"] == "day":
            for dream in payload.get("dreams") or []:
                dream_id = dream.get("id", dream.get("dream_id"))
                if dream_id is not None:
                    wanted.add(int(dream_id))
    public_ids = _public_ids(cur, wanted)
    ids = [row["id"] for row in rows]
    counts = {}
    mine = {}
    beach_eligible_ids = []
    beach_ids = set()
    if ids:
        cur.execute(
            """
            SELECT post_id, reaction, COUNT(*) AS n
            FROM feed_reactions
            WHERE post_id = ANY(%s)
            GROUP BY post_id, reaction
            """,
            (ids,),
        )
        for row in cur.fetchall():
            counts.setdefault(row["post_id"], {})[row["reaction"]] = int(row["n"])
        cur.execute(
            """
            SELECT post_id, reaction FROM feed_reactions
            WHERE viewer_id = %s AND post_id = ANY(%s)
            """,
            (viewer_id, ids),
        )
        for row in cur.fetchall():
            mine.setdefault(row["post_id"], []).append(row["reaction"])
        if viewer_id in (BEACH_AUTHOR_ID, BEACH_REACTOR_ID):
            beach_eligible_ids = [
                row["id"] for row in rows
                if row["user_id"] == BEACH_AUTHOR_ID and row["post_type"] in {"day", "achievement"}
            ]
            if beach_eligible_ids and viewer_id == BEACH_AUTHOR_ID:
                cur.execute(
                    """
                    SELECT DISTINCT post_id FROM feed_reactions
                    WHERE viewer_id = %s AND post_id = ANY(%s) AND reaction = ANY(%s)
                    """,
                    (BEACH_REACTOR_ID, beach_eligible_ids, sorted(PERSONAL_REACTIONS)),
                )
                beach_ids = {row["post_id"] for row in cur.fetchall()}
            elif beach_eligible_ids:
                beach_ids = {
                    post_id for post_id in beach_eligible_ids
                    if PERSONAL_REACTIONS.intersection(mine.get(post_id, ()))
                }
    posts = []
    for row in rows:
        retained=set(row.get('retained_dream_ids') or [])
        payload = redact_post(row["post_type"], row["payload"] or {}, public_ids | retained)
        if payload is None:
            continue
        payload=copy.deepcopy(payload)
        if row["post_type"] in {"day", "fulfillment"} and isinstance(payload.get("help_snapshot"), dict):
            current_help = live_help.get(int(row["user_id"]), {"dreams": 0, "residents": 0})
            if current_help["dreams"] > 0 and current_help["residents"] > 0:
                payload["help_snapshot"] = current_help
            else:
                payload.pop("help_snapshot", None)
        snapshots=row.get('media_snapshot') or {}
        for group in ([payload] if row['post_type'] in {'achievement','fulfillment'} else payload.get('dreams',[])):
            gid=group.get('dream_id',group.get('id'))
            if str(gid) in snapshots:
                group['photo_url']=f"/feed/posts/{row['id']}/photos/{gid}"
                if row['post_type']=='fulfillment': group['image']=group['photo_url']
        if row["post_type"] == "news":
            if (payload.get("carousel") or payload.get("single_personal")) and row.get("user_id"):
                author = " ".join(part for part in ((row.get("name") or "").strip(), (row.get("surname") or "").strip()) if part) or WELCOME_AUTHOR
                avatar = row.get("avatar_path")
            else:
                author = payload.get("author") or WELCOME_AUTHOR
                avatar = None
        else:
            author = " ".join(part for part in ((row.get("name") or "").strip(), (row.get("surname") or "").strip()) if part) or "Участник"
            avatar = row.get("avatar_path")
        created = row["created_at"]
        posts.append({
            "id": row["id"],
            "type": row["post_type"],
            "date": row["post_date"].isoformat(),
            "created_at": created.isoformat() if created else None,
            "author": author,
            "avatar_path": avatar,
            "mine": viewer_id is not None and row["user_id"] == viewer_id,
            "payload": payload,
            "reactions": counts.get(row["id"], {}),
            "my_reactions": mine.get(row["id"], []),
            "can_help": bool(row.get("author_has_contact")) if row.get("user_id") else False,
        })
        if row["id"] in beach_ids:
            posts[-1]["beach_mark"] = True
        if viewer_id == BEACH_REACTOR_ID and row["id"] in beach_eligible_ids:
            posts[-1]["beach_own_reactions"] = True
        posts[-1]["author_id"] = row["user_id"] if row["post_type"] != "news" else None
        if public:
            posts[-1]["payload"] = public_post_payload(row["post_type"], payload)
    if public:
        if after is not None:
            posts.reverse()
        return posts, rows[-1]["id"] if len(rows) == 40 else None
    if paginated:
        return posts, rows[-1]["id"] if len(rows) == 40 else None
    return posts


def public_post_payload(post_type, payload):
    if post_type == "news":
        result = dict(payload)
        if not str(result.get("image", "")).startswith("/assets/ui/"):
            result.pop("image", None)
        return result
    if post_type == 'fulfillment':
        return {k:payload[k] for k in ('dream_id','title','fulfilled_on','helpers','image','photo_url','help_snapshot') if k in payload}
    if post_type == "achievement":
        keys = ("dream_id", "title", "old", "new", "unit", "initial", "target", "delta", "percent", "photo_url")
        return {key: payload[key] for key in keys if key in payload}
    dreams = []
    for dream in payload["dreams"]:
        visible = {key: dream[key] for key in ("id", "dream_id", "title", "photo_url") if key in dream}
        visible["steps"] = [
            {key: step[key] for key in ("title", "completed", "waived") if key in step}
            for step in dream.get("steps", [])
        ]
        activity = dream.get("island_activity")
        if isinstance(activity, str):
            visible["island_activity"] = activity
        dreams.append(visible)
    result = {"dreams": dreams}
    if isinstance(payload.get('help_snapshot'),dict):
        result['help_snapshot']={k:payload['help_snapshot'][k] for k in ('dreams','residents') if k in payload['help_snapshot']}
    number = payload.get("journey_day_number")
    if type(number) is int and number > 0:
        result["journey_day_number"] = number
    return result


def publish_welcome(cur) -> dict:
    """Один утверждённый приветственный пост. Повтор возвращает ту же строку и не пишет вторую."""
    prepare_real_feed(cur)
    text = _WELCOME_TEXT.read_text(encoding="utf-8")
    cur.execute(
        """
        SELECT id FROM feed_posts
        WHERE post_type = 'news' AND payload->>'slug' = %s
        """,
        (WELCOME_SLUG,),
    )
    existing = cur.fetchone()
    if existing:
        return {"ok": True, "already": True, "id": existing["id"]}
    payload = {
        "slug": WELCOME_SLUG,
        "author": WELCOME_AUTHOR,
        "kind": "Новость Острова",
        "text": text,
        "image": WELCOME_IMAGE,
    }
    cur.execute("SAVEPOINT feed_welcome")
    try:
        cur.execute(
            """
            INSERT INTO feed_posts (user_id, post_type, post_date, status, payload)
            VALUES (NULL, 'news', %s, 'published', %s)
            RETURNING id
            """,
            (moscow_today(), Json(payload)),
        )
        row = cur.fetchone()
        cur.execute("RELEASE SAVEPOINT feed_welcome")
    except Exception:
        cur.execute("ROLLBACK TO SAVEPOINT feed_welcome")
        cur.execute(
            """
            SELECT id FROM feed_posts
            WHERE post_type = 'news' AND payload->>'slug' = %s
            """,
            (WELCOME_SLUG,),
        )
        row = cur.fetchone()
        if not row:
            raise
        return {"ok": True, "already": True, "id": row["id"]}
    return {"ok": True, "already": False, "id": row["id"]}


def backfill_support_phrases(cur):
    """Оформить прежние уведомления, сохранив их прочитанными."""
    cur.execute("""
        SELECT r.id, r.reaction
        FROM feed_reactions r JOIN feed_posts f ON f.id = r.post_id
        WHERE r.support_phrase IS NULL AND f.user_id <> r.viewer_id
          AND r.reaction = ANY(%s)
        FOR UPDATE OF r
    """, (list(SUPPORT_PHRASES),))
    rows = cur.fetchall()
    cur.executemany("""
        UPDATE feed_reactions SET support_phrase = %s,
            support_read_at = COALESCE(support_read_at, NOW())
        WHERE id = %s
    """, [(choice(SUPPORT_PHRASES[row["reaction"]]), row["id"]) for row in rows])
    return len(rows)


def unread_support_count(cur, user_id, installation_id=None):
    install_clause = "n.user_id = %s AND n.read_at IS NULL"
    params = [user_id, user_id, user_id]
    if installation_id:
        install_clause += " AND (n.installation_id IS NULL OR n.installation_id = %s)"
        params.append(str(installation_id))
    else:
        install_clause += " AND NOT EXISTS (SELECT 1 FROM pwa_install_state s WHERE s.user_id = n.user_id)"
    cur.execute(f"""
        SELECT (
            SELECT count(*) FROM feed_reactions r JOIN feed_posts f ON f.id = r.post_id
            WHERE f.user_id = %s AND f.status = 'published' AND r.viewer_id <> f.user_id
              AND r.support_phrase IS NOT NULL AND r.support_read_at IS NULL
        ) + (
            SELECT count(*) FROM dream_favorite_notifications n JOIN dreams d ON d.id = n.dream_id
            WHERE n.owner_id = %s AND d.user_id = n.owner_id AND n.notice_unread
              AND n.created_at >= TIMESTAMPTZ '2026-12-01 00:00:00+03'
        ) + (
            SELECT count(*) FROM app_install_notifications n
            WHERE {install_clause}
        ) AS count
    """, tuple(params))
    return cur.fetchone()["count"]


def mark_support_read(cur, user_id, ids, favorite_ids=(), install_ids=(), installation_id=None):
    if ids:
        cur.execute("""
            UPDATE feed_reactions r SET support_read_at = NOW() FROM feed_posts f
            WHERE f.id = r.post_id AND f.user_id = %s AND f.status = 'published'
              AND r.viewer_id <> f.user_id AND r.id = ANY(%s)
              AND r.support_phrase IS NOT NULL AND r.support_read_at IS NULL
        """, (user_id, ids))
    if favorite_ids:
        cur.execute("""
            UPDATE dream_favorite_notifications n SET notice_unread = FALSE FROM dreams d
            WHERE d.id = n.dream_id AND d.user_id = n.owner_id AND n.owner_id = %s
              AND n.id = ANY(%s) AND n.notice_unread
        """, (user_id, favorite_ids))
    if install_ids:
        cur.execute("""
            UPDATE app_install_notifications
            SET read_at = NOW()
            WHERE user_id = %s AND id = ANY(%s) AND read_at IS NULL
        """, (user_id, install_ids))
    return unread_support_count(cur, user_id, installation_id)


def reaction_notices(cur, user_id: int) -> list:
    """Личные реакции на посты жителя. Фирменная реакция новости в колокольчик не входит."""
    cur.execute(
        """
        SELECT r.id, r.reaction, r.created_at, r.post_id, f.post_type,
               r.support_phrase, r.support_read_at, u.name, u.surname, u.avatar_path
        FROM feed_reactions r
        JOIN feed_posts f ON f.id = r.post_id
        JOIN users u ON u.id = r.viewer_id
        WHERE f.user_id = %s
          AND f.status = 'published'
          AND r.viewer_id <> %s
              AND r.reaction <> 'together'
        ORDER BY r.created_at DESC
        """,
        (user_id, user_id),
    )
    labels = {"day": "День в пути", "achievement": "Событие"}
    notices = []
    for row in cur.fetchall():
        actor = " ".join(part for part in ((row.get("name") or "").strip(), (row.get("surname") or "").strip()) if part) or "Житель"
        created = row["created_at"]
        notices.append({
            "type": row["reaction"],
            "reaction_id": row["id"],
            "actor": actor,
            "avatar_path": row["avatar_path"],
            "support_phrase": row["support_phrase"],
            "unread": row["support_phrase"] is not None and row["support_read_at"] is None,
            "created_at": created.isoformat() if created else "",
            "post_id": row["post_id"],
            "dream": labels.get(row["post_type"], "Публикация"),
            "_at": created.isoformat() if created else "",
        })
    return notices


def set_feed_reaction(cur, viewer_id: int, post_id: int, reaction: str) -> dict:
    """Включает или снимает реакцию, предусмотренную шаблоном публикации."""
    prepare_real_feed(cur)
    cur.execute(
        """
        SELECT id, user_id, post_type, payload FROM feed_posts
        WHERE id = %s AND status = 'published'
        """,
        (post_id,),
    )
    post = cur.fetchone()
    if not post:
        return {"ok": False, "reason": "missing"}
    single_personal = bool((post["payload"] or {}).get("single_image"))
    if not reaction_allowed(post["post_type"], reaction, single_personal=single_personal):
        return {"ok": False, "reason": "unknown"}
    category = REACTION_CATEGORY.get(reaction)
    if category:
        # Сериализуем выбор категории для пары post/viewer: повторный запрос
        # не создаёт дублей, а категории остаются независимыми.
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"feed-reaction:{post_id}:{viewer_id}:{category}",))
        category_keys = [key for key, value in REACTION_CATEGORY.items() if value == category]
        cur.execute("SELECT 1 FROM feed_reactions WHERE post_id = %s AND viewer_id = %s AND reaction = %s", (post_id, viewer_id, reaction))
        was_selected = cur.fetchone() is not None
        cur.execute(
            "DELETE FROM feed_reactions WHERE post_id = %s AND viewer_id = %s AND reaction = ANY(%s)",
            (post_id, viewer_id, category_keys),
        )
        # Если выбрана уже активная реакция, это штатный toggle-off.
        if was_selected:
            return {"ok": True, "on": False, "inserted": False}
    cur.execute(
        """
        DELETE FROM feed_reactions
        WHERE post_id = %s AND viewer_id = %s AND reaction = %s
        RETURNING id
        """,
        (post_id, viewer_id, reaction),
    )
    if cur.fetchone():
        return {"ok": True, "on": False, "inserted": False}
    phrase = None
    if reaction in SUPPORT_PHRASES and post["user_id"] != viewer_id:
        cur.execute("SELECT support_phrase FROM feed_reactions WHERE post_id = %s AND reaction = %s ORDER BY created_at DESC LIMIT 3", (post_id, reaction))
        recent = {row["support_phrase"] for row in cur.fetchall() if row["support_phrase"]}
        candidates = [text for text in SUPPORT_PHRASES[reaction] if text not in recent] or list(SUPPORT_PHRASES[reaction])
        phrase = choice(candidates)
    cur.execute(
        """
        INSERT INTO feed_reactions (post_id, viewer_id, reaction, support_phrase)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (post_id, viewer_id, reaction) DO NOTHING
        RETURNING id
        """,
        (post_id, viewer_id, reaction, phrase),
    )
    inserted = cur.fetchone()
    return {
        "ok": True,
        "on": True,
        "inserted": inserted is not None,
        "author_id": post.get("user_id") if isinstance(post, dict) else post[1],
        "post_type": post.get("post_type") if isinstance(post, dict) else post[2],
    }

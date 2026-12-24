"""Real PostgreSQL / ASGI regressions. Never run against production."""
import os
if os.getenv('TZ009_INTEGRATION') != '1':
    import pytest
    pytest.skip('requires the isolated restored TZ009 database',allow_module_level=True)
import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
import main
import feed_core
import fulfillment_core as core

assert os.getenv('DB_NAME') in {'island_tz009','island_tz009_mobilefix_20261210'}


def sql(text,args=(),all_rows=False):
    c=main.get_db_connection()
    try:
        with c.cursor() as q:
            q.execute(text,args)
            out=(q.fetchall() if all_rows else q.fetchone()) if q.description else None
        c.commit()
        return out
    finally:main._return_conn(c)


def call(owner,method,path,body=None):
    async def run():
        cookies={main.SESSION_COOKIE_NAME:main._session_token(owner)} if owner else {}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),base_url='https://isolated.test',cookies=cookies) as client:
            return await client.request(method,path,json=body)
    return asyncio.run(run())


@pytest.fixture
def people(monkeypatch):
    # Tests of global quotas must be isolated from manual mobile smoke posts.
    monkeypatch.setattr(core,'publication_day',lambda cur:date(2040,1,1))
    ids=[sql("INSERT INTO users(name,surname) VALUES('TZ009','Изолированный тест') RETURNING id")['id'] for _ in range(3)]
    yield ids
    dreams=[r['id'] for r in sql('SELECT id FROM dreams WHERE user_id=ANY(%s)',(ids,),True)]
    logs=[r['id'] for r in sql('SELECT id FROM dreams_log WHERE dream_id=ANY(%s)',(dreams,),True)]
    posts=[r['id'] for r in sql('SELECT id FROM feed_posts WHERE user_id=ANY(%s)',(ids,),True)]
    sql('DELETE FROM feed_reactions WHERE post_id=ANY(%s)',(posts,))
    sql('DELETE FROM feed_posts WHERE id=ANY(%s)',(posts,))
    sql('DELETE FROM dream_fulfillment_helpers WHERE fulfillment_id=ANY(%s)',(logs,))
    sql('DELETE FROM dream_status_events WHERE dream_id=ANY(%s)',(dreams,))
    sql('DELETE FROM dreams_log WHERE id=ANY(%s)',(logs,))
    sql('DELETE FROM dreams WHERE id=ANY(%s)',(dreams,))
    sql('DELETE FROM users WHERE id=ANY(%s)',(ids,))


def dream(owner,public=True):
    return sql("INSERT INTO dreams(user_id,dream,date,status_id,is_public) VALUES(%s,'TZ009 проверяемая мечта',CURRENT_DATE,1,%s) RETURNING id",(owner,public))['id']


def body(**kw):
    payload=dict(request_key=str(uuid4()),fulfilled_on=core.datetime.now(core.MOSCOW).date().isoformat(),helper_ids=[],private_thanks='',publish=True)
    payload.update(kw)
    return payload


def confirmation(owner,did,payload=None):
    r=call(owner,'POST',f'/dreams/{did}/fulfillments',payload or body())
    assert r.status_code==200,r.text
    return r.json()


def test_confirmation_idempotency_and_real_repeat(people):
    owner,helper,_=people;did=dream(owner);payload=body();payload.update(helper_ids=[helper],private_thanks='Личная благодарность',publish=False)
    first=confirmation(owner,did,payload);again=confirmation(owner,did,payload)
    assert first['fulfillment_id']==again['fulfillment_id'] and again['already']
    assert sql('SELECT count(*) AS n FROM dreams_log WHERE dream_id=%s',(did,))['n']==1
    row=sql('SELECT date,confirmed_at,private_thanks FROM dreams_log WHERE id=%s',(first['fulfillment_id'],))
    assert row['confirmed_at'] and row['private_thanks']=='Личная благодарность'
    accidental=confirmation(owner,did,dict(payload,request_key=str(uuid4())))
    assert accidental['fulfillment_id']==first['fulfillment_id'] and accidental['already'] and accidental['count']==1
    second=confirmation(owner,did,dict(payload,request_key=str(uuid4()),repeat=True))
    assert second['fulfillment_id']!=first['fulfillment_id'] and not second['already'] and second['count']==2
    c=main.get_db_connection()
    try:
        with c.cursor() as q:assert core.help_totals(q,helper)=={'dreams':1,'residents':1,'cases':2}
    finally:main._return_conn(c)
    changed=dict(payload,private_thanks='Изменённый повтор')
    assert call(owner,'POST',f'/dreams/{did}/fulfillments',changed).status_code==409


def test_fulfillment_cancels_only_today_and_future_open_steps(people):
    owner = people[0]
    did = dream(owner)
    today = datetime.now(core.MOSCOW).date()
    past_done = sql("INSERT INTO dreams_steps(dream_id,title,deadline,completed) VALUES(%s,'past done',%s,true) RETURNING id", (did, today - timedelta(days=1),))['id']
    past_open = sql("INSERT INTO dreams_steps(dream_id,title,deadline) VALUES(%s,'past open',%s) RETURNING id", (did, today - timedelta(days=1),))['id']
    today_open = sql("INSERT INTO dreams_steps(dream_id,title,deadline) VALUES(%s,'today open',%s) RETURNING id", (did, today))['id']
    future_open = sql("INSERT INTO dreams_steps(dream_id,title,deadline) VALUES(%s,'future open',%s) RETURNING id", (did, today + timedelta(days=1),))['id']
    result = confirmation(owner, did, body(publish=False))
    assert result['cancelled_steps'] == 2
    assert sql('SELECT completed,deleted FROM dreams_steps WHERE id=%s', (past_done,)) == {'completed': True, 'deleted': False}
    assert sql('SELECT completed,deleted FROM dreams_steps WHERE id=%s', (past_open,)) == {'completed': False, 'deleted': False}
    assert sql('SELECT completed,deleted FROM dreams_steps WHERE id=%s', (today_open,)) == {'completed': False, 'deleted': True}
    assert sql('SELECT completed,deleted FROM dreams_steps WHERE id=%s', (future_open,)) == {'completed': False, 'deleted': True}
    event = sql('SELECT cancelled_step_ids FROM dream_status_events WHERE dream_id=%s ORDER BY id DESC LIMIT 1', (did,))
    assert set(event['cancelled_step_ids']) == {today_open, future_open}


def test_repeat_cancels_only_new_today_and_future_steps(people):
    owner = people[0]
    did = dream(owner)
    first = confirmation(owner, did, body(publish=False))
    today = datetime.now(core.MOSCOW).date()
    new_step = sql("INSERT INTO dreams_steps(dream_id,title,deadline) VALUES(%s,'repeat future',%s) RETURNING id", (did, today + timedelta(days=2),))['id']
    second = confirmation(owner, did, body(publish=False, repeat=True))
    assert second['cancelled_steps'] == 1 and second['fulfillment_id'] != first['fulfillment_id']
    assert sql('SELECT deleted FROM dreams_steps WHERE id=%s', (new_step,))['deleted']


def test_concurrent_same_request_one_event(people):
    owner=people[0];did=dream(owner);payload=body();payload['publish']=False
    with ThreadPoolExecutor(max_workers=6) as pool:
        results=list(pool.map(lambda _:confirmation(owner,did,payload),range(6)))
    assert len({r['fulfillment_id'] for r in results})==1


def test_concurrent_different_requests_same_dream_one_event(people):
    owner=people[0];did=dream(owner)
    payloads=[body(request_key=str(uuid4()),publish=False) for _ in range(6)]
    with ThreadPoolExecutor(max_workers=6) as pool:
        results=list(pool.map(lambda p:confirmation(owner,did,p),payloads))
    assert len({r['fulfillment_id'] for r in results})==1
    assert sum(not r.get('already') for r in results)==1
    assert sql('SELECT count(*) AS n FROM dreams_log WHERE dream_id=%s',(did,))['n']==1


def test_parallel_same_intent_repeat_one_event(people):
    owner=people[0];did=dream(owner);first=confirmation(owner,did,body(publish=False))
    repeat_payload=body(publish=False,repeat=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        results=list(pool.map(lambda _:confirmation(owner,did,repeat_payload),range(6)))
    assert len({r['fulfillment_id'] for r in results})==1
    assert sum(not r.get('already') for r in results)==1
    assert sql('SELECT count(*) AS n FROM dreams_log WHERE dream_id=%s',(did,))['n']==2


def test_concurrent_uuid_for_different_dreams_is_conflict_not_500(people):
    owner=people[0];dreams=[dream(owner),dream(owner)];p=body();p['publish']=False
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda did:call(owner,'POST',f'/dreams/{did}/fulfillments',p),dreams))
    assert sorted(r.status_code for r in results)==[200,409]


def test_global_limit_four_requests_same_author(people):
    owner=people[0];dreams=[dream(owner) for _ in range(4)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda did:confirmation(owner,did),dreams))
    assert sum(r['publication']['status']=='published' for r in results)==3
    assert sql("SELECT count(*) AS n FROM feed_posts WHERE user_id=%s AND post_type='fulfillment'",(owner,))['n']==3
    assert sql('SELECT count(*) AS n FROM dreams_log WHERE dream_id=ANY(%s)',(dreams,))['n']==4


def test_global_limit_across_owners(people):
    owners=[people[0],people[1],people[2],people[0]];dreams=[dream(o) for o in owners]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda pair:confirmation(*pair),zip(owners,dreams)))
    assert sum(r['publication']['status']=='published' for r in results)==3


def test_same_dream_one_post_and_actual_execution_date(people):
    owner=people[0];did=dream(owner);payload=body();payload['fulfilled_on']=(date.today()-timedelta(days=2)).isoformat()
    one=confirmation(owner,did,payload);two=confirmation(owner,did)
    assert one['publication']['status']=='published'
    assert two['already'] and two['fulfillment_id']==one['fulfillment_id']
    p=sql('SELECT payload,post_date FROM feed_posts WHERE id=%s',(one['publication']['post_id'],))
    assert p['payload']['fulfilled_on']==payload['fulfilled_on']
    assert p['post_date'].isoformat()!=payload['fulfilled_on']


def test_private_and_declined_never_use_quota_and_count_daily(people):
    owner=people[0];private=dream(owner,False);declined=dream(owner)
    p=body();p['private_thanks']='TZ009_PRIVATE_SENTINEL'
    assert confirmation(owner,private,p)['publication']['reason']=='private'
    assert confirmation(owner,private,dict(p,request_key=str(uuid4())))['publication']['reason']=='private'
    p=body();p['publish']=False
    assert confirmation(owner,declined,p)['publication']['reason']=='declined'
    assert sql('SELECT count(*) AS n FROM feed_posts WHERE user_id=%s',(owner,))['n']==0
    sql("UPDATE dreams_log SET confirmed_at='2042-01-01 00:30:00+03' WHERE owner_id=%s",(owner,))
    c=main.get_db_connection()
    try:
        with c.cursor() as q:assert core.daily_count(q,date(2042,1,1))==2
    finally:main._return_conn(c)


def test_public_payload_never_contains_private_thanks(people):
    owner,helper,_=people;did=dream(owner);p=body();p.update(helper_ids=[helper],private_thanks='TZ009_PRIVATE_SENTINEL')
    result=confirmation(owner,did,p);pid=result['publication']['post_id']
    r=call(None,'GET',f'/api/public/island/posts/{pid}')
    assert r.status_code==200 and 'TZ009_PRIVATE_SENTINEL' not in r.text
    payload=r.json()['posts'][0]['payload']
    assert payload['helpers'][0]['id']==helper
    assert set(payload['help_snapshot'])=={'dreams','residents'}


def test_external_help_without_text_is_retained_privately(people):
    owner=people[0];did=dream(owner);p=body();p.update(external_help=True,publish=False)
    result=confirmation(owner,did,p)
    assert sql('SELECT external_help,private_thanks FROM dreams_log WHERE id=%s',(result['fulfillment_id'],))=={'external_help':True,'private_thanks':None}
    assert call(owner,'POST',f'/dreams/{did}/fulfillments',dict(p,external_help=False)).status_code==409


def test_help_snapshot_is_frozen_and_includes_private_deleted_dreams(people):
    owner,helper,other=people;private=dream(owner,False)
    p=body();p.update(helper_ids=[helper],publish=False)
    confirmation(owner,private,p)
    profile=call(helper,'GET',f'/dreams?user_id={helper}').json()
    assert profile['dreams']==[] and profile['dreams_fulfilled_by_me']==1
    own=dream(helper);day=datetime.now(core.MOSCOW).date()
    sql("INSERT INTO dreams_steps(dream_id,title,deadline,completed) VALUES(%s,'Сделано',%s,true)",(own,day))
    c=main.get_db_connection()
    try:
        with c.cursor() as q:
            post=feed_core.decide_day(q,helper,True,day)
        c.commit()
    finally:main._return_conn(c)
    assert post['status']=='published'
    snapshot=sql('SELECT payload FROM feed_posts WHERE id=%s',(post['id'],))['payload']['help_snapshot']
    assert snapshot=={'dreams':1,'residents':1}
    confirmation(other,dream(other,False),p)
    assert call(owner,'DELETE',f'/dreams/{private}?user_id={owner}').status_code==200
    assert sql('SELECT payload FROM feed_posts WHERE id=%s',(post['id'],))['payload']['help_snapshot']==snapshot
    c=main.get_db_connection()
    try:
        with c.cursor() as q:assert core.help_totals(q,helper)=={'dreams':2,'residents':2,'cases':2}
    finally:main._return_conn(c)


def test_failure_choice_preserves_history_and_return(people):
    owner=people[0];did=dream(owner);today=datetime.now(core.MOSCOW).date();tomorrow=today+timedelta(days=1)
    completed=sql("INSERT INTO dreams_steps(dream_id,title,deadline,completed) VALUES(%s,'История',%s,true) RETURNING id",(did,today))['id']
    future=sql("INSERT INTO dreams_steps(dream_id,title,deadline) VALUES(%s,'Будущее',%s) RETURNING id",(did,tomorrow))['id']
    r=call(owner,'POST',f'/dreams/{did}/failure',{'comment':'Личный комментарий','cancel_future':True})
    assert r.status_code==200 and r.json()['cancelled']==1
    assert sql('SELECT deleted FROM dreams_steps WHERE id=%s',(future,))['deleted']
    assert sql('SELECT completed,deleted FROM dreams_steps WHERE id=%s',(completed,))=={'completed':True,'deleted':False}
    assert sql('SELECT count(*) AS n FROM dreams_log WHERE dream_id=%s',(did,))['n']==0
    r=call(owner,'PATCH',f'/dreams/{did}?user_id={owner}',{'status_id':1})
    assert r.status_code==200,r.text
    assert sql('SELECT status_id FROM dreams WHERE id=%s',(did,))['status_id']==1
    assert sql('SELECT count(*) AS n FROM dream_status_events WHERE dream_id=%s',(did,))['n']==2


def test_failure_keep_future_and_no_duplicate(people):
    owner=people[0];did=dream(owner);sid=sql("INSERT INTO dreams_steps(dream_id,title,deadline) VALUES(%s,'Будущее',CURRENT_DATE+1) RETURNING id",(did,))['id']
    for _ in range(2):assert call(owner,'POST',f'/dreams/{did}/failure',{'cancel_future':False}).status_code==200
    assert not sql('SELECT deleted FROM dreams_steps WHERE id=%s',(sid,))['deleted']
    assert sql('SELECT count(*) AS n FROM dream_status_events WHERE dream_id=%s',(did,))['n']==1


def test_completed_cannot_return_to_plan_or_fail(people):
    owner=people[0];did=dream(owner);confirmation(owner,did,dict(body(),publish=False))
    assert call(owner,'PATCH',f'/dreams/{did}?user_id={owner}',{'status_id':1}).status_code==409
    assert call(owner,'POST',f'/dreams/{did}/failure',{'cancel_future':True}).status_code==409
    failed_id=sql("SELECT id FROM dreams_statuses WHERE code='failed'")['id']
    assert call(owner,'PATCH',f'/dreams/{did}?user_id={owner}',{'status_id':failed_id}).status_code==409


def test_owner_only_and_legacy_bypasses_closed(people):
    owner,other,_=people;did=dream(owner)
    assert call(None,'POST',f'/dreams/{did}/fulfillments',body()).status_code==401
    assert call(other,'POST',f'/dreams/{did}/fulfillments',body()).status_code==404
    assert call(owner,'PATCH',f'/dreams/{did}?user_id={owner}',{'status_id':3}).status_code==409
    for method,path,data in [('POST',f'/dreams/{did}/accept-completion',{'user_id':owner}),('POST',f'/dreams/{did}/helped',{'user_id':other}),('DELETE',f'/dreams/{did}/helped?user_id={other}',None)]:
        assert call(owner,method,path,data).status_code==409
    assert sql('SELECT count(*) AS n FROM dreams_log WHERE dream_id=%s',(did,))['n']==0


def test_publication_failure_keeps_committed_event(people,monkeypatch):
    owner,helper,_=people;did=dream(owner);p=body()
    p.update(helper_ids=[helper],external_helpers=['Друг вне Острова'],private_thanks='Спасибо за поддержку',external_help=True)
    def fail(*args):raise RuntimeError('simulated INSERT failure')
    with monkeypatch.context() as m:
        m.setattr(core,'publish_fulfillment',fail)
        first=confirmation(owner,did,p)
    assert first['publication']['status']=='pending'
    assert sql('SELECT status_id FROM dreams WHERE id=%s',(did,))['status_id']==3
    second=confirmation(owner,did,p)
    assert second['fulfillment_id']==first['fulfillment_id'] and second['publication']['status']=='published'
    assert sql('SELECT count(*) AS n FROM dreams_log WHERE dream_id=%s',(did,))['n']==1
    assert sql('SELECT count(*) AS n FROM dream_fulfillment_helpers WHERE fulfillment_id=%s',(first['fulfillment_id'],))['n']==1
    assert sql('SELECT external_helpers,private_thanks FROM dreams_log WHERE id=%s',(first['fulfillment_id'],))=={'external_helpers':['Друг вне Острова'],'private_thanks':'Спасибо за поддержку'}
    assert sql('SELECT count(*) AS n FROM feed_posts WHERE fulfillment_id=%s',(first['fulfillment_id'],))['n']==1


def test_failed_insert_transaction_does_not_consume_quota(people,monkeypatch):
    owner=people[0];did=dream(owner)
    def failed_snapshot(*args):raise RuntimeError('simulated failure after INSERT')
    with monkeypatch.context() as m:
        m.setattr(core,'snapshot_photo',failed_snapshot)
        result=confirmation(owner,did)
    assert result['publication']['status']=='pending'
    assert sql('SELECT count(*) AS n FROM feed_posts WHERE user_id=%s',(owner,))['n']==0
    assert all(confirmation(owner,dream(owner))['publication']['status']=='published' for _ in range(3))


def test_invalid_photo_is_rejected_before_fulfillment_is_created(people):
    owner=people[0];did=dream(owner);p=body()
    p['photo_data']='data:image/png;base64,bm90LWEtaW1hZ2U='
    response=call(owner,'POST',f'/dreams/{did}/fulfillments',p)
    assert response.status_code==422
    assert sql('SELECT count(*) AS n FROM dreams_log WHERE dream_id=%s',(did,))['n']==0
    assert sql('SELECT count(*) AS n FROM feed_posts WHERE fulfillment_dream_id=%s',(did,))['n']==0


def test_midnight_new_quota_and_confirmation_calendar(people,monkeypatch):
    owner=people[0];did=dream(owner);day=date(2026,12,15)
    monkeypatch.setattr(core,'publication_day',lambda cur:day)
    first=confirmation(owner,did)
    assert first['publication']['status']=='published'
    second=confirmation(owner,did)
    assert second['already'] and second['fulfillment_id']==first['fulfillment_id']
    monkeypatch.setattr(core,'publication_day',lambda cur:day+timedelta(days=1))
    assert confirmation(owner,did)['already']
    sql("UPDATE dreams_log SET confirmed_at='2026-12-15 20:59:59+00' WHERE dream_id=%s",(did,))
    c=main.get_db_connection()
    try:
        with c.cursor() as q:assert core.daily_count(q,day)==1 and core.daily_count(q,day+timedelta(days=1))==0
    finally:main._return_conn(c)


def test_delete_preserves_post_image_history_reactions(people):
    owner,helper,_=people;did=dream(owner)
    filename='tz009-'+str(uuid4())+'.png';source=core.ROOT/'private_media'/'dreams'/filename
    source.write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j3ioAAAAASUVORK5CYII='))
    sql('UPDATE dreams SET image_url=%s WHERE id=%s',('dreams/'+filename,did))
    p=body();p['helper_ids']=[helper];result=confirmation(owner,did,p);pid=result['publication']['post_id']
    original=sql('SELECT payload,post_date,created_at FROM feed_posts WHERE id=%s',(pid,))
    sql("INSERT INTO feed_reactions(post_id,viewer_id,reaction) VALUES(%s,%s,'proud')",(pid,helper))
    r=call(owner,'DELETE',f'/dreams/{did}?user_id={owner}')
    assert r.status_code==200,r.text
    assert sql('SELECT payload,post_date,created_at FROM feed_posts WHERE id=%s',(pid,))==original
    assert sql('SELECT count(*) AS n FROM dreams_log WHERE dream_id=%s',(did,))['n']==1
    assert sql('SELECT count(*) AS n FROM feed_reactions WHERE post_id=%s',(pid,))['n']==1
    assert call(None,'GET',f'/feed/posts/{pid}/photos/{did}').status_code==200
    assert call(None,'GET',f'/dreams/{did}/photo').status_code==404
    assert did not in [d['id'] for d in call(owner,'GET',f'/dreams?user_id={owner}').json()['dreams']]
    assert call(None,'GET',f'/api/public/island/posts/{pid}').json()['posts'][0]['id']==pid
    assert confirmation(owner,did,p)['fulfillment_id']==result['fulfillment_id']
    source.unlink()


def test_delete_preserves_both_slides_of_existing_day_post(people):
    owner=people[0];first=dream(owner);second=dream(owner)
    from psycopg2.extras import Json
    payload={'dreams':[{'id':first,'title':'Первый слайд','steps':[{'title':'Шаг 1','completed':True,'waived':False}]},
                       {'id':second,'title':'Второй слайд','steps':[{'title':'Шаг 2','completed':False,'waived':True}]}]}
    post=sql("INSERT INTO feed_posts(user_id,post_type,post_date,status,payload) VALUES(%s,'day',CURRENT_DATE,'published',%s) RETURNING id",(owner,Json(payload)))['id']
    assert call(owner,'DELETE',f'/dreams/{first}?user_id={owner}').status_code==200
    assert sql('SELECT payload FROM feed_posts WHERE id=%s',(post,))['payload']==payload
    visible=call(None,'GET',f'/api/public/island/posts/{post}').json()['posts'][0]['payload']['dreams']
    assert [g['id'] for g in visible]==[first,second]


def test_replacing_photo_then_deleting_does_not_rewrite_post_snapshot(people):
    owner=people[0];did=dream(owner)
    files=[core.ROOT/'private_media'/'dreams'/('tz009-'+str(uuid4())+'.png') for _ in range(2)]
    try:
        for n,p in enumerate(files):p.write_bytes(b'photo snapshot '+str(n).encode())
        sql('UPDATE dreams SET image_url=%s WHERE id=%s',('dreams/'+files[0].name,did))
        result=confirmation(owner,did);pid=result['publication']['post_id']
        before=sql('SELECT media_snapshot FROM feed_posts WHERE id=%s',(pid,))['media_snapshot']
        sql('UPDATE dreams SET image_url=%s WHERE id=%s',('dreams/'+files[1].name,did))
        assert call(owner,'DELETE',f'/dreams/{did}?user_id={owner}').status_code==200
        assert sql('SELECT media_snapshot FROM feed_posts WHERE id=%s',(pid,))['media_snapshot']==before
        assert call(None,'GET',f'/feed/posts/{pid}/photos/{did}').content==files[0].read_bytes()
    finally:
        for p in files:p.unlink(missing_ok=True)


def test_empty_collective_day_is_published_once():
    day=date(2055,1,1)
    c=main.get_db_connection()
    try:
        with c.cursor() as q:
            assert feed_core.publish_collective_day(q,day)=='created'
            assert feed_core.publish_collective_day(q,day)=='already'
            q.execute("SELECT payload FROM feed_posts WHERE post_type='news' AND post_date=%s",(day,))
            p=q.fetchone()['payload']['collective']
            assert p['participants_done']==0 and p['steps_done']==0 and p['fulfilled_dreams']==0
        c.rollback()
    finally:main._return_conn(c)


def test_compatible_rollback_disables_writes_without_losing_reads(people,monkeypatch):
    owner=people[0];did=dream(owner);result=confirmation(owner,did)
    monkeypatch.setenv('ISLAND_FULFILLMENT_WRITE','0')
    assert call(owner,'POST',f'/dreams/{did}/fulfillments',body()).status_code==503
    assert call(None,'GET',f"/api/public/island/posts/{result['publication']['post_id']}").status_code==200
    assert sql('SELECT count(*) AS n FROM dreams_log WHERE dream_id=%s',(did,))['n']==1


def test_prepared_feed_reads_do_not_run_ddl(people):
    c=main.get_db_connection();queries=[]
    class Recording:
        connection=c
        def __init__(self,cur):self.cur=cur
        def execute(self,query,args=()):queries.append(query.strip().split()[0]);return self.cur.execute(query,args)
        def fetchone(self):return self.cur.fetchone()
    try:
        with c.cursor() as q:feed_core.prepare_real_feed(Recording(q))
        assert queries==['SELECT']
    finally:main._return_conn(c)


def test_concurrent_feed_and_unread_queries_do_not_deadlock(people):
    def read(i):
        c=main.get_db_connection()
        try:
            with c.cursor() as q:
                if i%2:feed_core.list_visible_posts(q,people[0])
                else:feed_core.unread_support_count(q,people[0])
            c.rollback()
        finally:main._return_conn(c)
    with ThreadPoolExecutor(max_workers=8) as pool:list(pool.map(read,range(40)))

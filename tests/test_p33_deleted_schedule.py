"""API regression; opt in only on a restored isolated database."""
import os
import pytest
if os.getenv('P33_INTEGRATION') != '1':
    pytest.skip('requires restored isolated PostgreSQL', allow_module_level=True)
assert os.environ['DB_NAME'].startswith('island_filter_align_')
import asyncio
import httpx
import main

def test_deleted_dream_steps_are_inactive_and_history_retained():
    c = main.get_db_connection()
    def sql(query, args=(), many=False):
        with c.cursor() as q:
            q.execute(query, args)
            result = (q.fetchall() if many else q.fetchone()) if q.description else None
        c.commit()
        return result
    owner = sql("INSERT INTO users(name) VALUES('P33 isolated') RETURNING id")['id']
    did = sql("INSERT INTO dreams(user_id,date,dream,status_id,is_public) VALUES(%s,CURRENT_DATE,'P33 fixture',1,true) RETURNING id", (owner,))['id']
    ids = [sql("INSERT INTO dreams_steps(dream_id,title,deadline,completed,waived,deleted) VALUES(%s,'P33 fixture',CURRENT_DATE + %s,%s,false,false) RETURNING id", (did, offset, done))['id'] for offset, done in [(-2,False),(-1,True),(1,False)]]
    async def call(method, path, body=None):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),base_url='https://isolated.test',cookies={main.SESSION_COOKIE_NAME:main._session_token(owner)}) as client:
            return await client.request(method,path,json=body)
    def api(method,path,body=None): return asyncio.run(call(method,path,body))
    try:
        before = sql('SELECT to_jsonb(s) AS data FROM dreams_steps s WHERE dream_id=%s ORDER BY id',(did,),True)
        event = sql("INSERT INTO dreams_steps_events(step_id,dream_id,user_id,event_type,message) VALUES(%s,%s,%s,'note','P33 historical note') RETURNING id",(ids[1],did,owner))['id']
        posts = sql('SELECT md5(coalesce(string_agg(to_jsonb(p)::text,\'\' ORDER BY id),\'\')) AS hash FROM feed_posts p')['hash']
        assert len(api('GET',f'/schedule?user_id={owner}&date_from=2000-01-01&date_to=2099-01-01').json()['items']) == 3
        response = api('DELETE',f'/dreams/{did}?user_id={owner}')
        assert response.status_code == 200, response.text
        assert api('GET',f'/schedule?user_id={owner}&date_from=2000-01-01&date_to=2099-01-01').json()['items'] == []
        for extra in ('','&include_deleted=true'):
            assert api('GET',f'/dreams?user_id={owner}'+extra).json()['dreams'] == []
        for sid in ids:
            for mark in ({'completed':True},{'waived':True,'note':'blocked'}):
                response = api('PATCH',f'/dreams/{did}/steps/{sid}?user_id={owner}',mark)
                assert response.status_code == 404, response.text
        assert sql('SELECT to_jsonb(s) AS data FROM dreams_steps s WHERE dream_id=%s ORDER BY id',(did,),True) == before
        assert sql('SELECT message FROM dreams_steps_events WHERE id=%s',(event,))['message'] == 'P33 historical note'
        assert sql('SELECT md5(coalesce(string_agg(to_jsonb(p)::text,\'\' ORDER BY id),\'\')) AS hash FROM feed_posts p')['hash'] == posts
    finally:
        sql('DELETE FROM dreams_steps_events WHERE user_id=%s',(owner,))
        sql('DELETE FROM dream_status_events WHERE dream_id=%s',(did,))
        sql('DELETE FROM dreams WHERE user_id=%s',(owner,))
        sql('DELETE FROM users WHERE id=%s',(owner,))
        main._return_conn(c)

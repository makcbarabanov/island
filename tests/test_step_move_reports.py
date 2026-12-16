"""Integration checks, enabled only against an explicitly isolated database."""
import asyncio
import os
from datetime import date

import pytest

if os.getenv("ISLAND_MOVE_REPORT_INTEGRATION") != "1":
    pytest.skip("requires a restored, isolated PostgreSQL database", allow_module_level=True)

import main
import feed_core

DAY = date(2026, 12, 7)
NEXT = date(2026, 12, 8)


def sql(query, params=(), *, all_rows=False):
    c = main.get_db_connection()
    try:
        with c.cursor() as q:
            q.execute(query, params)
            result = (q.fetchall() if all_rows else q.fetchone()) if q.description else None
        c.commit()
        return result
    finally:
        main._return_conn(c)


@pytest.fixture
def resident(monkeypatch):
    assert os.environ["DB_NAME"] == "move_report_20261207"
    monkeypatch.setenv("SESSION_SECRET", "isolated-step-move-report-session-secret-32-bytes")
    monkeypatch.setattr(main, "moscow_today", lambda: DAY)
    monkeypatch.setattr(feed_core, "moscow_today", lambda: DAY)
    owner = sql("INSERT INTO users (name,surname) VALUES (%s,%s) RETURNING id", ("Тест", "Перенос"))["id"]
    dream = sql("INSERT INTO dreams (user_id,dream,date,is_public) VALUES (%s,%s,%s,true) RETURNING id", (owner,"Тестовая открытая мечта",DAY))["id"]
    return owner, dream


def step(resident, day, *, completed=False, waived=False, title="Действие"):
    return sql("INSERT INTO dreams_steps (dream_id,title,deadline,completed,waived,deleted) VALUES (%s,%s,%s,%s,%s,false) RETURNING id", (resident[1],title,day,completed,waived))["id"]


async def call(resident, method, path, body=None):
    import json
    from urllib.parse import urlsplit
    cookie = f"{main.SESSION_COOKIE_NAME}={main._session_token(resident[0])}"
    parts=urlsplit(path)
    events=[]
    async def send(event):
        events.append(event)
    async def receive():
        return {"type":"http.request","body":json.dumps(body).encode() if body is not None else b""}
    await main.app({"type":"http","asgi":{"version":"3.0"},"http_version":"1.1", "scheme":"https",
                    "method":method,"path":parts.path,"raw_path":parts.path.encode(),"query_string":parts.query.encode(),
                    "root_path":"","headers":[(b"content-type",b"application/json"),(b"cookie",cookie.encode())],
                    "client":("127.0.0.1",12345),"server":("isolated.local",443)},receive,send)
    data=json.loads(b"".join(e.get("body",b"") for e in events))
    assert events[0]["status"]==200, (path,events[0]["status"],data)
    return data


async def move(resident, sid, day, **fields):
    return await call(resident,"PATCH",f"/dreams/{resident[1]}/steps/{sid}?user_id={resident[0]}",dict(deadline=day.isoformat(),**fields))


async def offer(resident, day=DAY):
    return await call(resident,"POST",f"/feed/day/offer?day={day.isoformat()}")


async def publish(resident, day=DAY, publish=True):
    return await call(resident,"POST","/feed/day",{"day":day.isoformat(),"publish":publish})


def post(resident, day=DAY):
    return sql("SELECT id,status,payload,post_date FROM feed_posts WHERE user_id=%s AND post_type='day' AND post_date=%s",(resident[0],day))


def test_unmarked_move_completes_source_without_counting_move(resident):
    async def run():
        step(resident,DAY,completed=True,title="Сделано")
        sid=step(resident,DAY,title="На завтра")
        assert not (await offer(resident))["ask"]
        moved=await move(resident,sid,NEXT)
        assert moved["report_days"]==[DAY.isoformat(),NEXT.isoformat()]
        assert moved["step"]["completed"] is False and moved["step"]["waived"] is False
        assert (await offer(resident))["ask"]
        assert not (await offer(resident,NEXT))["ask"]
        saved=await publish(resident)
        assert saved["status"]=="published"
        assert post(resident)["payload"]["dreams"][0]["steps"]==[{"title":"Сделано","completed":True,"waived":False}]
        again=await publish(resident)
        assert again["already"] and not (await offer(resident))["ask"]
        assert (await move(resident,sid,NEXT))["report_days"]==[]
        row=sql("SELECT completed,waived,deadline FROM dreams_steps WHERE id=%s",(sid,))
        assert not row["completed"] and not row["waived"] and row["deadline"]==NEXT
        activity=sql("SELECT marked_day FROM feed_day_activity WHERE user_id=%s",(resident[0],))
        assert activity["marked_day"]==DAY
    asyncio.run(run())


@pytest.mark.parametrize("completed,waived",[(True,False),(False,True)])
def test_marked_move_into_day_preserves_status(resident,completed,waived):
    async def run():
        step(resident,DAY,completed=True,title="Первое")
        sid=step(resident,NEXT,completed=completed,waived=waived,title="Перенесено")
        moved=await move(resident,sid,DAY,note="Фактическая дата")
        assert moved["step"]["completed"]==completed and moved["step"]["waived"]==waived
        assert (await offer(resident))["ask"]
        await publish(resident)
        steps=post(resident)["payload"]["dreams"][0]["steps"]
        assert len(steps)==2 and sum(s["completed"] for s in steps)==1+int(completed)
        assert sql("SELECT count(*) AS n FROM dreams_steps_events WHERE step_id=%s AND event_type='deadline_changed'",(sid,))["n"]==1
        await move(resident,sid,DAY,note="Фактическая дата")
        assert sql("SELECT count(*) AS n FROM dreams_steps_events WHERE step_id=%s AND event_type='deadline_changed'",(sid,))["n"]==1
    asyncio.run(run())


def test_unmarked_move_into_day_still_blocks_publication(resident):
    async def run():
        step(resident,DAY,completed=True)
        sid=step(resident,NEXT,title="Ещё не выполнено")
        await move(resident,sid,DAY)
        assert not (await offer(resident))["ask"]
        assert (await publish(resident))["reason"]=="unmarked_steps"
        assert post(resident) is None
    asyncio.run(run())


def test_existing_post_and_reactions_are_not_rewritten(resident):
    async def run():
        sid=step(resident,DAY,completed=True)
        await publish(resident)
        original=post(resident)
        sql("INSERT INTO feed_reactions(post_id,viewer_id,reaction) VALUES (%s,%s,%s)",(original["id"],resident[0],"proud"))
        await move(resident,sid,NEXT)
        assert not (await offer(resident))["ask"]
        assert post(resident)==original
        assert sql("SELECT count(*) AS n FROM feed_reactions WHERE post_id=%s",(original["id"],))["n"]==1
    asyncio.run(run())


def test_decline_stays_declined(resident):
    async def run():
        step(resident,DAY,completed=True)
        assert (await publish(resident,publish=False))["status"]=="declined"
        sid=step(resident,NEXT,completed=True,title="Другое действие")
        await move(resident,sid,DAY)
        assert not (await offer(resident))["ask"]
        assert (await publish(resident))["status"]=="declined"
        assert post(resident)["status"]=="declined"
    asyncio.run(run())


def test_after_midnight_uses_report_day_not_request_day(resident,monkeypatch):
    async def run():
        monkeypatch.setattr(main,"moscow_today",lambda:NEXT)
        monkeypatch.setattr(feed_core,"moscow_today",lambda:NEXT)
        sid=step(resident,NEXT,completed=True)
        await move(resident,sid,DAY)
        assert (await offer(resident))["ask"]
        await publish(resident)
        assert post(resident)["post_date"]==DAY
        assert not (await offer(resident, date(2026,12,6)))["ask"]
    asyncio.run(run())


def test_closed_dream_does_not_enter_public_snapshot(resident):
    async def run():
        step(resident,DAY,completed=True,title="Открыто")
        closed=sql("INSERT INTO dreams(user_id,dream,date,is_public) VALUES(%s,%s,%s,false) RETURNING id",(resident[0],"Закрыто",DAY))["id"]
        private=(resident[0],closed)
        sid=step(private,NEXT,completed=True,title="Секрет")
        await move(private,sid,DAY)
        await publish(resident)
        snapshot=post(resident)["payload"]
        assert [d["id"] for d in snapshot["dreams"]]==[resident[1]]
        assert "Секрет" not in str(snapshot)
    asyncio.run(run())


def test_private_library_step_blocks_day_offer_without_public_payload(resident):
    """P-22: owner-visible private library steps still gate the offer."""
    async def run():
        step(resident, DAY, completed=True, title="Открыто")
        library = sql(
            """INSERT INTO dreams (user_id, dream, date, is_public, rule_code, settings)
               VALUES (%s, %s, %s, false, 'books_reading', %s)
               RETURNING id""",
            (resident[0], "Библиотека", DAY, '{"library_mode": true}'),
        )["id"]
        library_step = sql(
            """INSERT INTO dreams_steps
               (dream_id, title, deadline, completed, waived, deleted, reading_step)
               VALUES (%s, %s, %s, false, false, false, %s)
               RETURNING id""",
            (library, "Слушать книгу по 30 минут", DAY,
             '{"action":"listen","amount":"30","unit":"minute","period":"day","source_id":1}'),
        )["id"]
        sql(
            "INSERT INTO dream_books (dream_id, title, status) VALUES (%s, %s, 'listening')",
            (library, "Тестовая книга"),
        )
        blocked = await offer(resident)
        assert blocked["ask"] is False
        sql("UPDATE dreams_steps SET completed=true WHERE id=%s", (library_step,))
        opened = await offer(resident)
        assert opened["ask"] is True
        # The private library dream remains absent from the public report preview.
        assert all(item["id"] != library for item in opened["preview"]["dreams"])
    asyncio.run(run())


def test_parallel_publication_creates_one_post(resident):
    async def run():
        step(resident,DAY,completed=True)
        results=await asyncio.gather(publish(resident),publish(resident))
        assert all(r["ok"] for r in results)
        assert sql("SELECT count(*) AS n FROM feed_posts WHERE user_id=%s AND post_type='day'",(resident[0],))["n"]==1
    asyncio.run(run())


def test_maks_actual_restored_scenario(monkeypatch):
    assert os.environ["DB_NAME"]=="move_report_20261207"
    monkeypatch.setenv("SESSION_SECRET","isolated-step-move-report-session-secret-32-bytes")
    monkeypatch.setattr(main,"moscow_today",lambda:NEXT)
    monkeypatch.setattr(feed_core,"moscow_today",lambda:NEXT)
    maks=(1,275)
    async def run():
        assert post(maks) is None
        row=sql("SELECT completed,waived,deadline FROM dreams_steps WHERE id=8483")
        assert row=={"completed":False,"waived":False,"deadline":NEXT}
        # Reproduce the pre-move state only in the restored copy.
        await move(maks,8483,DAY)
        assert not (await offer(maks))["ask"]
        result=await move(maks,8483,NEXT)
        assert result["report_days"]==[DAY.isoformat(),NEXT.isoformat()]
        preview=await offer(maks)
        assert preview["ask"]
        steps=[s for d in preview["preview"]["dreams"] for s in d["steps"]]
        assert len(steps)==9 and sum(s["completed"] for s in steps)==5
        assert not any(s["title"]=="Пищевая пауза" for s in steps)
        saved=await call(maks,"POST","/feed/day",{"day":DAY.isoformat(),"publish":True,"include_diary_comments":True})
        assert saved["ok"] and saved["status"]=="published"
        original=post(maks)
        assert {d["id"] for d in original["payload"]["dreams"]}=={22,174,275,569}
        assert (await publish(maks))["already"]
        assert post(maks)==original and not (await offer(maks))["ask"]
    asyncio.run(run())

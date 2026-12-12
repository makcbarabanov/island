"""Phone disclosure checks for the release and the rollback image."""
import os

import pytest
from fastapi.testclient import TestClient

if os.getenv("PHONE_PRIVACY_QA") != "1":
    pytest.skip("requires the isolated PostgreSQL copies", allow_module_level=True)

assert (os.environ["DB_HOST"], os.environ["DB_PORT"]) == ("127.0.0.1", "55432")
assert os.environ["DB_NAME"] in {"island_v549_integration", "island_v548_privacy_nomig"}

import main


def sql(query, args=()):
    conn = main.get_db_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(query, args)
            return next(iter(cur.fetchone().values())) if cur.description else None
    finally:
        main._return_conn(conn)


def test_third_party_phone_requires_session_and_consent():
    phone = "+70000000415"
    owner = sql("INSERT INTO users(name,phone,telegram) VALUES ('Phone QA',%s,'phone_qa') RETURNING id", (phone,))
    viewer = sql("INSERT INTO users(name) VALUES ('Viewer QA') RETURNING id")
    dream = sql("""INSERT INTO dreams(user_id,dream,date,status_id,is_public)
                   VALUES (%s,'Privacy QA',CURRENT_DATE,1,true) RETURNING id""", (owner,))
    try:
        sql("INSERT INTO user_dream_favorites(user_id,dream_id) VALUES (%s,%s)", (viewer, dream))
        guest = TestClient(main.app, base_url="https://qa.invalid")
        resident = TestClient(main.app, base_url="https://qa.invalid",
                              cookies={main.SESSION_COOKIE_NAME: main._session_token(viewer)})
        self_client = TestClient(main.app, base_url="https://qa.invalid",
                                 cookies={main.SESSION_COOKIE_NAME: main._session_token(owner)})
        assert self_client.get("/users/me").json()["phone"] == phone
        assert resident.get(f"/users/me?user_id={owner}").status_code == 403
        assert guest.get(f"/dreams/{dream}/contact").status_code == 401

        def check(expected):
            for client, wanted in [(resident, expected), (guest, None)]:
                listings = [client.get("/dreams/showcase")]
                if client is resident:
                    listings.append(client.get(f"/dreams/showcase?showcase_filter=favorites&user_id={viewer}"))
                for response in listings:
                    assert response.status_code == 200
                    card = next(row for row in response.json()["dreams"] if row["id"] == dream)
                    assert card.get("phone") == wanted
                    if client is guest:
                        assert "phone" not in card
                assert client.get(f"/admin/users/{owner}").json()["phone"] == wanted
                assert next(row for row in client.get("/admin/users").json() if row["id"] == owner)["phone"] == wanted
                assert client.put(f"/admin/users/{owner}", json={}).json()["phone"] == wanted
            assert resident.get(f"/dreams/{dream}/contact").json()["phone"] == expected

        check(None)
        if os.environ["DB_NAME"] == "island_v549_integration":
            sql("UPDATE users SET phone_visible=true WHERE id=%s", (owner,))
            check(phone)
            sql("UPDATE users SET phone_visible=false WHERE id=%s", (owner,))
            check(None)
    finally:
        sql("DELETE FROM dreams WHERE id=%s", (dream,))
        sql("DELETE FROM users WHERE id=ANY(%s)", ([owner, viewer],))

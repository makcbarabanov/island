"""API checks on the isolated, fully restored contact-rules database."""
import os
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

if os.getenv("SHOWCASE_CONTACTS_INTEGRATION") != "1":
    pytest.skip("requires the isolated contacts restore", allow_module_level=True)

assert (os.getenv("DB_HOST"), os.getenv("DB_PORT")) == ("127.0.0.1", "55432")
assert os.getenv("DB_NAME") == "island_v549_integration"

import main


def db(query, params=()):
    conn = main.get_db_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(query, params)
            return next(iter(cur.fetchone().values())) if cur.description else None
    finally:
        main._return_conn(conn)


@pytest.fixture
def scenario():
    owner = db("INSERT INTO users(name,phone) VALUES ('Vitrine QA','+70000000342') RETURNING id")
    viewer = db("INSERT INTO users(name) VALUES ('Viewer QA') RETURNING id")
    api = TestClient(main.app, base_url="https://local-fixture.test")
    dream = None
    try:
        created = api.post("/dreams", json={"user_id": owner, "dream": "Vitrine QA", "is_public": True})
        assert created.status_code == 200, created.text
        dream = created.json()["id"]
        api.cookies.set(main.SESSION_COOKIE_NAME, main._session_token(owner))
        edited = api.patch(f"/dreams/{dream}?user_id={owner}", json={"dream": "Vitrine QA edited", "is_public": True})
        assert edited.status_code == 200, edited.text
        api.cookies.clear()
        yield api, owner, viewer, dream
    finally:
        if dream:
            db("DELETE FROM dreams WHERE id=%s", (dream,))
        db("DELETE FROM users WHERE id=ANY(%s)", ([owner, viewer],))


def test_showcase_hides_and_restores_open_dream_and_counts(scenario):
    api, owner, viewer, dream = scenario
    db("INSERT INTO user_dream_favorites (user_id,dream_id) VALUES (%s,%s)", (viewer, dream))
    db("INSERT INTO user_dream_likes (user_id,dream_id) VALUES (%s,%s)", (viewer, dream))

    def listing(filter_name):
        response = api.get("/dreams/showcase", params={"user_id": viewer, "showcase_filter": filter_name})
        assert response.status_code == 200
        return response.json()

    def eligible(want):
        for name in ("all", "new", "favorites", "likes"):
            assert any(d["id"] == dream for d in listing(name)["dreams"]) is want
        data = api.get(f"/dreams/showcase/counts?user_id={viewer}").json()
        assert (data["favorites"], data["likes"]) == (int(want), int(want))
        assert db("SELECT is_public FROM dreams WHERE id=%s", (dream,)) is True

    def owner_patch(path, payload):
        owner_api = TestClient(main.app, base_url="https://local-fixture.test",
                               cookies={main.SESSION_COOKIE_NAME: main._session_token(owner)})
        response = owner_api.patch(path, json=payload)
        assert response.status_code == 200, response.text

    eligible(False)
    owner_patch("/users/me/contact", {"channel": "telegram", "value": "qa_v549"})
    eligible(True)
    api.cookies.set(main.SESSION_COOKIE_NAME, main._session_token(viewer))
    item = next(d for d in listing("all")["dreams"] if d["id"] == dream)
    assert item["phone"] is None
    owner_patch("/users/me/contact", {"channel": "telegram", "value": ""})
    eligible(False)
    owner_patch("/users/me/phone-visible", {"visible": True})
    eligible(True)
    assert next(d for d in listing("all")["dreams"] if d["id"] == dream)["phone"] == "+70000000342"
    api.cookies.clear()
    assert "phone" not in next(d for d in listing("all")["dreams"] if d["id"] == dream)
    owner_patch("/users/me/phone-visible", {"visible": False})
    eligible(False)
    assert db("SELECT contact_whatsapp FROM users WHERE id=%s", (owner,)) is None
    owner_patch("/users/me/contact", {"channel": "contact_whatsapp", "value": "+70000000342"})
    eligible(True)


def test_contact_reminder_requires_time_and_real_events(scenario):
    api, owner, _, dream = scenario
    api.cookies.set(main.SESSION_COOKIE_NAME, main._session_token(owner))
    assert api.get("/users/me/showcase-contact").json() == {"available": False}

    def reminder():
        response = api.get(f"/dreams/notifications?user_id={owner}")
        assert response.status_code == 200, response.text
        return response.json()["contact_reminder"]

    def event(at=None):
        db("""INSERT INTO dream_like_notifications(owner_id,dream_id,created_at)
               VALUES (%s,%s,COALESCE(%s,clock_timestamp()))""", (owner, dream, at))

    def last_presentation(hours):
        db("UPDATE contact_reminder_state SET shown_at=clock_timestamp()-%s WHERE user_id=%s",
           (timedelta(hours=hours), owner))
        return db("SELECT shown_at FROM contact_reminder_state WHERE user_id=%s", (owner,))

    def action(which, state):
        response = api.post("/dreams/notifications/contact-reminder", json={**state, "action": which})
        assert response.status_code == 200

    assert reminder() is None
    db("UPDATE users SET email='qa@example.test' WHERE id=%s", (owner,))
    event()
    assert reminder() is None
    db("UPDATE users SET email=NULL WHERE id=%s", (owner,))
    first = reminder()
    assert first and reminder() == first
    action("later", first)
    assert reminder() is None

    # Correct interval and just one new event is insufficient.
    old = last_presentation(25)
    db("UPDATE dream_like_notifications SET created_at=%s WHERE owner_id=%s", (old - timedelta(seconds=1), owner))
    event()
    assert reminder() is None
    # Two new events and less than 24 hours is insufficient.
    last_presentation(23)
    event()
    assert reminder() is None
    last_presentation(25)
    second = reminder()
    assert second and second != first
    action("go", second)
    assert reminder() is None

    last_presentation(25)
    third = reminder()
    assert third
    action("dismiss", third)
    last_presentation(25)
    assert reminder() is None
    db("UPDATE users SET phone_visible=true WHERE id=%s", (owner,))
    assert reminder() is None
    db("UPDATE users SET phone_visible=false WHERE id=%s", (owner,))
    assert reminder() is None

"""Account phone changes against an isolated restored PostgreSQL database."""

import os

import pytest
from fastapi.testclient import TestClient

if os.getenv("PHONE_CHANGE_QA") != "1":
    pytest.skip("requires the isolated phone-change database", allow_module_level=True)

assert (os.getenv("DB_HOST"), os.getenv("DB_PORT"), os.getenv("DB_NAME")) == (
    "127.0.0.1", "55432", "island_v551_release_restore"
)

import main


def db(query, args=()):
    conn = main.get_db_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(query, args)
            return next(iter(cur.fetchone().values())) if cur.description else None
    finally:
        main._return_conn(conn)


def test_phone_change_history_and_reuse():
    first, second, third = "+70000002541", "+70000002542", "+70000002543"
    owner_password, next_owner_password = "fixture-owner-pass", "fixture-next-pass"
    owner = db(
        "INSERT INTO users(name,phone,password_hash,telegram) VALUES ('Phone QA',%s,%s,'phone_qa') RETURNING id",
        (first, main.bcrypt.hash(owner_password)),
    )
    reused = None
    try:
        def visitor():
            return TestClient(main.app, base_url="https://qa.invalid")

        def login(number, password=owner_password):
            return visitor().post("/login", json={"phone": number, "password": password})

        account = TestClient(
            main.app, base_url="https://qa.invalid",
            cookies={main.SESSION_COOKIE_NAME: main._session_token(owner)},
        )

        def change(number, confirmed=True):
            return account.patch(
                "/users/me/contact", json={"channel": "phone", "value": number, "confirmed": confirmed}
            )

        assert login(first).status_code == 200
        assert change("+7 (000) 000-25-42", confirmed=False).status_code == 409
        assert login(first).status_code == 200
        assert not db("SELECT count(*) FROM user_phone_change_history WHERE user_id=%s", (owner,))
        assert change("+7 (000) 000-25-42").json()["value"] == second
        assert login(second).json()["id"] == owner
        assert account.patch("/users/me/preferred-contact", json={"channel": "phone"}).status_code == 200
        db("UPDATE user_phone_change_history SET changed_at='2026-12-12T21:30:00Z' WHERE user_id=%s", (owner,))
        failure = login(first)
        assert failure.status_code == 400
        assert failure.json()["detail"] == "Вы изменили номер телефона 13.12.2026. Для входа используйте новый номер телефона"
        assert main.SESSION_COOKIE_NAME not in failure.cookies
        assert second not in failure.text
        assert "Вы изменили" not in login(first, "wrong-pass").text

        assert change("8 (000) 000-25-43").json()["value"] == third
        assert login(third).json()["id"] == owner
        assert "13.12.2026" in login(first).json()["detail"]
        assert "Вы изменили" in login(second).json()["detail"]
        assert account.get("/users/me").json()["preferred_contact_channel"] == "phone"

        reused = db(
            "INSERT INTO users(name,phone,password_hash) VALUES ('Reused QA',%s,%s) RETURNING id",
            (first, main.bcrypt.hash(next_owner_password)),
        )
        assert login(first, next_owner_password).json()["id"] == reused
        assert login(first).json()["detail"] == "Неверный пароль"
        assert change(first).status_code == 409
        assert login(third).json()["id"] == owner
        assert visitor().patch("/users/me", json={"user_id": owner, "phone": second}).status_code == 401

        # A formatted legacy current owner must also prevent an old-number hint.
        db("UPDATE users SET phone='+7 (000) 000-25-41' WHERE id=%s", (reused,))
        assert "Вы изменили" not in login(first).text
    finally:
        db("DELETE FROM users WHERE id=ANY(%s)", ([owner] + ([reused] if reused else []),))

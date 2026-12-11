from types import SimpleNamespace

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

import main
from feed_core import public_post_payload, redact_post


@pytest.mark.parametrize("path", [
    "/dreams?user_id=123",
    "/steps/events?user_id=123",
    "/schedule?user_id=123",
    "/dreams/1/measure-log?user_id=123",
    "/users/me?user_id=123",
    "/users/me",
    "/dreams/notifications?user_id=123",
    "/dreams/notifications/unread",
    "/dreams/1/contact",
    "/dreams/showcase?user_id=123&showcase_filter=in_progress",
    "/api/public/island/residents/1",
])
def test_public_access_boundaries(monkeypatch, path):
    def no_database():
        raise AssertionError("Unauthorized request reached the DB")

    monkeypatch.setattr(main, "get_db_connection", no_database)
    assert TestClient(main.app).get(path).status_code == 401


def test_showcase_contact_fields_hidden_from_guests():
    row = {"user_telegram": "@a", "user_vk": "https://vk.com/a", "user_phone": "+7999"}
    assert main._showcase_contact_fields(row, include_contacts=False) == {}
    assert main._showcase_contact_fields(row, include_contacts=True) == {
        "telegram": "@a",
        "vk": "https://vk.com/a",
        "phone": "+7999",
    }


def test_public_day_filters_closed_dreams_and_internal_fields():
    payload = {"private": "internal", "dreams": [
        {"id": 1, "title": "Open", "steps": [{"title": "Step", "completed": True, "note": "private"}]},
        {"id": 2, "title": "Closed", "steps": []},
    ]}
    assert public_post_payload("day", redact_post("day", payload, {1})) == {
        "dreams": [{"id": 1, "title": "Open", "steps": [{"title": "Step", "completed": True}]}],
    }
    assert redact_post("day", payload, set()) is None


@pytest.mark.parametrize("handler,args", [
    (main.get_dreams, (19,)),
    (main.list_step_events, (19,)),
])
def test_buddy_access_uses_session_identity(monkeypatch, handler, args):
    class Cursor:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass

    monkeypatch.setattr(main, "_require_session_user", lambda request: 11)
    monkeypatch.setattr(main, "get_db_connection", lambda: SimpleNamespace(cursor=lambda **kwargs: Cursor()))
    monkeypatch.setattr(main, "_return_conn", lambda conn: None)

    def deny(cursor, viewer_id, owner_id):
        assert (viewer_id, owner_id) == (11, 19)
        return False

    monkeypatch.setattr(main, "_can_view_lk", deny)
    with pytest.raises(HTTPException) as exc:
        handler(*args, request=object(), viewer_id=19)
    assert exc.value.status_code == 403

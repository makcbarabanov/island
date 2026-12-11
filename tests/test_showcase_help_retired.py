import pytest
from fastapi.testclient import TestClient

import main


@pytest.mark.parametrize("action", ["help-intent", "completion-request", "revision", "decline-help"])
def test_retired_help_endpoints_return_410_without_using_db(monkeypatch, action):
    def unexpected_connection():
        pytest.fail("retired help must not access the database")

    monkeypatch.setattr(main, "get_db_connection", unexpected_connection)
    response = TestClient(main.app).post(f"/dreams/123/{action}", json={"user_id": 7})
    assert response.status_code == 410


@pytest.mark.parametrize("old_filter", ["helping", "helped", "in_progress"])
def test_retired_showcase_filters_have_no_results_or_counters(monkeypatch, old_filter):
    def unexpected_connection():
        pytest.fail("retired filter must not access the database")

    monkeypatch.setattr(main, "get_db_connection", unexpected_connection)
    response = TestClient(main.app).get("/dreams/showcase", params={"showcase_filter": old_filter})
    assert response.status_code == 200
    assert response.json() == {
        "dreams": [],
        "counts": {"helping": 0, "helped": 0, "in_progress": 0, "pending_completion": 0},
    }

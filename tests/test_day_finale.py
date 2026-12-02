"""Демо А2 одного дня. База не нужна."""

from feed_demo import finale_payload, finale_summary


def groups():
    return [
        {"id": 10, "title": "Море", "steps": [
            {"title": "Выйти", "completed": True, "waived": False},
            {"title": "Вернуться", "completed": False, "waived": False},
        ]},
        {"id": 11, "title": "Гора", "steps": [
            {"title": "Подъём", "completed": False, "waived": True},
        ]},
    ]


def test_summary_counts_completed_only():
    summary = finale_summary(groups())
    assert summary == {"done": 1, "total": 3, "dreams": 2}


def test_a2_keeps_one_snapshot():
    source = groups()
    payload = finale_payload(source)
    assert payload["day_finale"] == "a2"
    assert payload["demo_label"] == "ДЕМО А2"
    assert payload["image"] == "/assets/ui/feed-day-path.png"
    assert payload["summary"] == {"done": 1, "total": 3, "dreams": 2}
    assert payload["dreams"] == source
    payload["dreams"][0]["title"] = "изменено"
    assert source[0]["title"] == "Море"

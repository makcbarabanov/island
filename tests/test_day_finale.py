"""Два финала одного дня. База не нужна."""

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


def test_variants_share_the_snapshot_and_differ_by_finale():
    source = groups()
    detailed = finale_payload(source, "a")
    emotional = finale_payload(source, "b")
    assert detailed["day_finale"] == "a"
    assert emotional["day_finale"] == "b"
    assert detailed["demo_label"] == "ДЕМО А"
    assert emotional["demo_label"] == "ДЕМО Б"
    assert detailed["dreams"] == emotional["dreams"] == source
    assert detailed["summary"] == emotional["summary"]
    assert detailed["image"] == emotional["image"] == "/assets/ui/feed-day-path.png"
    detailed["dreams"][0]["title"] = "изменено"
    assert source[0]["title"] == "Море"
    assert emotional["dreams"][0]["title"] == "Море"

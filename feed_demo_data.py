"""Разбор согласованного сценария демонстрационной ленты декабря 2026.

Сценарий — текст. Результат — строки для отдельных демо-таблиц.
Настоящие мечты, шаги и числа здесь не читаются и не меняются.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional

AUTHORS = {
    "Макс": {"key": "max", "user_id": 1},
    "Тимур": {"key": "timur", "user_id": 29},
    "Светлана": {"key": "svetlana", "user_id": 17},
}
STEP_STATE = {
    "Выполнил": "done",
    "Не выполнил": "skipped",
    "Не отметил": "unmarked",
}
REACTIONS = {
    "proud": "Горжусь",
    "believe": "Верю в тебя",
    "with_you": "Я с тобой",
    "together": "Мечты реальнее вместе",
}
RUN_ID = "dec2026"
VIRTUAL_DATE = "2026-12-30"

_DAY = re.compile(r"^(\d{1,2}) декабря\s*$")
_PERSON = re.compile(r"^(Макс|Тимур) — ([APZUMN])\b")
_DREAM = re.compile(r"^\\?- Мечта: (.+?)\s*$")
_STEP = re.compile(r"^\\?- Шаг \d+: (.+?) — (Выполнил|Не выполнил|Не отметил)\s*$")
_EVENT = re.compile(
    r"^(\d{1,2}) декабря: ([0-9 ]+) → ([0-9 ]+) ([^;]+); изменение ([+\-−0-9 ]+)"
)
_NEWS = re.compile(
    r"^(\d{1,2}) декабря(?: \d{2}:\d{2})? — (\d+)(?: жителей)?(?: \(\+(\d+)\))?, (\d+)(?: мечт)?(?: \(\+(\d+)\))?"
)


def progress_percent(start: float, current: float, target: float) -> Optional[int]:
    span = target - start
    if span == 0:
        return None
    return int(round((current - start) / span * 100))


def _num(text: str) -> int:
    cleaned = text.replace(" ", "").replace("−", "-").replace("+", "")
    cleaned = "".join(ch for ch in cleaned if ch.isdigit() or ch == "-")
    return int(cleaned or "0")


def parse_scenario(text: str) -> dict:
    lines = [line.replace("\\", "").strip() for line in text.splitlines()]
    posts: List[dict] = []
    section = "days"
    current_day = None
    current_author = None
    current_code = None
    current_dream = None
    dreams: List[dict] = []

    def flush_day():
        nonlocal dreams, current_dream, current_author, current_code
        if current_dream:
            dreams.append(current_dream)
            current_dream = None
        if not current_author or not current_day or current_code == "N":
            dreams = []
            current_author = None
            current_code = None
            return
        steps = [step for dream in dreams for step in dream["steps"]]
        posts.append({
            "author_key": AUTHORS[current_author]["key"],
            "user_id": AUTHORS[current_author]["user_id"],
            "post_type": "day",
            "post_date": f"2026-12-{int(current_day):02d}",
            "payload": {
                "code": current_code,
                "dreams": dreams,
                "summary": {
                    "total": len(steps),
                    "done": sum(1 for step in steps if step["state"] == "done"),
                    "skipped": sum(1 for step in steps if step["state"] == "skipped"),
                    "unmarked": sum(1 for step in steps if step["state"] == "unmarked"),
                },
            },
        })
        dreams = []
        current_author = None
        current_code = None

    event_author = None
    for raw in lines:
        line = raw.strip()
        if line.startswith("4."):
            flush_day()
            section = "events"
            continue
        if line.startswith("5."):
            section = "news"
            continue
        if line.startswith("6."):
            section = "done"
            continue
        if section == "days":
            day = _DAY.match(line)
            if day and int(day.group(1)) <= 21:
                flush_day()
                current_day = day.group(1)
                continue
            person = _PERSON.match(line)
            if person:
                flush_day()
                current_author = person.group(1)
                current_code = person.group(2)
                dreams = []
                current_dream = None
                continue
            dream = _DREAM.match(line)
            if dream and current_author:
                if current_dream:
                    dreams.append(current_dream)
                current_dream = {"title": dream.group(1).strip(), "steps": []}
                continue
            step = _STEP.match(line)
            if step and current_dream is not None:
                current_dream["steps"].append({
                    "title": step.group(1).strip(),
                    "state": STEP_STATE[step.group(2)],
                })
        elif section == "events":
            if line in AUTHORS:
                event_author = line
                continue
            matched = _EVENT.match(line)
            if matched and event_author:
                start = {"Макс": 100, "Тимур": 3, "Светлана": 80}[event_author]
                target = {"Макс": 1000000, "Тимур": 100, "Светлана": 60}[event_author]
                unit = {"Макс": "руб.", "Тимур": "подп.", "Светлана": "кг"}[event_author]
                title = {
                    "Макс": "Скопить миллион рублей",
                    "Тимур": "100 подписчиков в ВК",
                    "Светлана": "Снизить вес",
                }[event_author]
                old, new = _num(matched.group(2)), _num(matched.group(3))
                posts.append({
                    "author_key": AUTHORS[event_author]["key"],
                    "user_id": AUTHORS[event_author]["user_id"],
                    "post_type": "event",
                    "post_date": f"2026-12-{int(matched.group(1)):02d}",
                    "payload": {
                        "title": title,
                        "unit": unit,
                        "start": start,
                        "old": old,
                        "new": new,
                        "target": target,
                        "delta": new - old,
                        "percent": progress_percent(start, new, target),
                    },
                })
        elif section == "news":
            if "Добро пожаловать" in line:
                continue
            matched = _NEWS.match(line)
            if matched:
                posts.append({
                    "author_key": "island",
                    "user_id": None,
                    "post_type": "news",
                    "post_date": f"2026-12-{int(matched.group(1)):02d}",
                    "payload": {
                        "title": "Сегодня Остров стал больше",
                        "residents": int(matched.group(2)),
                        "residents_delta": int(matched.group(3) or 0),
                        "dreams": int(matched.group(4)),
                        "dreams_delta": int(matched.group(5) or 0),
                    },
                })
    flush_day()
    reactions = [
        {"post_author": "max", "post_type": "day", "post_date": "2026-12-01", "viewer_id": 29, "reaction": "proud"},
        {"post_author": "timur", "post_type": "event", "post_date": "2026-12-07", "viewer_id": 1, "reaction": "believe"},
        {"post_author": "svetlana", "post_type": "event", "post_date": "2026-12-16", "viewer_id": 1, "reaction": "with_you"},
    ]
    return {
        "run_id": RUN_ID,
        "virtual_date": VIRTUAL_DATE,
        "label": "ДЕМО",
        "posts": posts,
        "reactions": reactions,
    }

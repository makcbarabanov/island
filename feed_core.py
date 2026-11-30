"""Лента Острова: свои публикации «День в пути» и «Достижение».

Чужие посты не отдаются: круг читателей в спецификации не задан.
Дата дня — календарный день Europe/Moscow.
"""
from __future__ import annotations

import os
from datetime import datetime
from zoneinfo import ZoneInfo

from psycopg2.extras import Json

MOSCOW = ZoneInfo("Europe/Moscow")


def real_publish_enabled() -> bool:
    """Настоящие публикации закрыты, пока запуск не включён явно."""
    return os.getenv("FEED_REAL_PUBLISH", "").strip().lower() in {"1", "true", "yes", "on"}


def moscow_today():
    return datetime.now(MOSCOW).date()


def ensure_feed_posts(cur) -> None:
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS feed_posts (
            id BIGSERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            post_type TEXT NOT NULL CHECK (post_type IN ('day', 'achievement')),
            post_date DATE NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('published', 'declined')),
            payload JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (user_id, post_type, post_date)
        )
        """
    )


def _num(value):
    if value is None:
        return None
    return float(value)


def day_groups(cur, user_id: int, day) -> list:
    cur.execute(
        """
        SELECT d.id AS dream_id, d.dream AS title, s.title AS step_title,
               s.completed, s.waived
        FROM dreams d
        JOIN dreams_steps s ON s.dream_id = d.id
        WHERE d.user_id = %s
          AND COALESCE(d.archived, false) = false
          AND COALESCE(s.deleted, false) = false
          AND s.deadline = %s
        ORDER BY d.id, s.id
        """,
        (user_id, day),
    )
    groups = []
    index = {}
    for row in cur.fetchall():
        dream_id = row["dream_id"]
        if dream_id not in index:
            index[dream_id] = {"id": dream_id, "title": (row["title"] or "").strip() or "Мечта", "steps": []}
            groups.append(index[dream_id])
        index[dream_id]["steps"].append({
            "title": (row["step_title"] or "").strip() or "Шаг",
            "completed": bool(row["completed"]),
            "waived": bool(row["waived"]),
        })
    return groups


def day_is_complete(groups: list) -> bool:
    steps = [step for dream in groups for step in dream["steps"]]
    return bool(steps) and all(step["completed"] and not step["waived"] for step in steps)


def _existing(cur, user_id: int, post_type: str, day):
    cur.execute(
        """
        SELECT id, status FROM feed_posts
        WHERE user_id = %s AND post_type = %s AND post_date = %s
        """,
        (user_id, post_type, day),
    )
    return cur.fetchone()


def day_offer(cur, user_id: int, day=None) -> dict:
    day = day or moscow_today()
    groups = day_groups(cur, user_id, day)
    existing = _existing(cur, user_id, "day", day)
    return {
        "ask": day_is_complete(groups) and existing is None,
        "date": day.isoformat(),
        "preview": {"dreams": groups},
    }


def decide_day(cur, user_id: int, publish: bool, day=None) -> dict:
    if not real_publish_enabled():
        return {"ok": False, "reason": "not_launched"}
    day = day or moscow_today()
    groups = day_groups(cur, user_id, day)
    if not groups:
        return {"ok": False, "reason": "no_steps"}
    existing = _existing(cur, user_id, "day", day)
    if existing:
        return {"ok": True, "already": True, "status": existing["status"]}
    status = "published" if publish else "declined"
    cur.execute(
        """
        INSERT INTO feed_posts (user_id, post_type, post_date, status, payload)
        VALUES (%s, 'day', %s, %s, %s)
        ON CONFLICT (user_id, post_type, post_date) DO NOTHING
        RETURNING id, status
        """,
        (user_id, day, status, Json({"dreams": groups})),
    )
    row = cur.fetchone()
    if not row:
        again = _existing(cur, user_id, "day", day)
        return {"ok": True, "already": True, "status": again["status"] if again else status}
    return {"ok": True, "already": False, "status": row["status"], "id": row["id"]}


def publish_due_day_posts(cur, day=None) -> int:
    """23:59: опубликовать день, если человек не ответил «Нет» и поста ещё нет."""
    if not real_publish_enabled():
        return 0
    day = day or moscow_today()
    cur.execute(
        """
        SELECT DISTINCT d.user_id
        FROM dreams d
        JOIN dreams_steps s ON s.dream_id = d.id
        WHERE COALESCE(d.archived, false) = false
          AND COALESCE(s.deleted, false) = false
          AND s.deadline = %s
          AND NOT EXISTS (
              SELECT 1 FROM feed_posts f
              WHERE f.user_id = d.user_id AND f.post_type = 'day' AND f.post_date = %s
          )
        """,
        (day, day),
    )
    created = 0
    for row in cur.fetchall():
        result = decide_day(cur, int(row["user_id"]), True, day)
        if result.get("ok") and not result.get("already") and result.get("status") == "published":
            created += 1
    return created


def achievement_allowed(cur, user_id: int, dream_id: int, old_value, new_value) -> tuple:
    cur.execute("SELECT user_id, dream, measure_unit FROM dreams WHERE id = %s", (dream_id,))
    dream = cur.fetchone()
    if not dream or int(dream["user_id"]) != int(user_id):
        return False, "not_owner", None
    cur.execute(
        """
        SELECT old_value, new_value, unit
        FROM dream_measure_log
        WHERE dream_id = %s
        ORDER BY id DESC
        LIMIT 1
        """,
        (dream_id,),
    )
    log = cur.fetchone()
    if not log:
        return False, "no_change", None
    if _num(log["old_value"]) != _num(old_value) or _num(log["new_value"]) != _num(new_value):
        return False, "mismatch", None
    if _num(log["old_value"]) is not None and _num(log["old_value"]) == _num(log["new_value"]):
        return False, "unchanged", None
    existing = _existing(cur, user_id, "achievement", moscow_today())
    if existing and existing["status"] == "published":
        return False, "day_full", None
    payload = {
        "dream_id": dream_id,
        "title": (dream["dream"] or "").strip() or "Мечта",
        "old": _num(log["old_value"]),
        "new": _num(log["new_value"]),
        "unit": log["unit"] or dream["measure_unit"] or "",
    }
    payload["delta"] = None if payload["old"] is None else payload["new"] - payload["old"]
    return True, "ok", payload


def publish_achievement(cur, user_id: int, dream_id: int, old_value, new_value) -> dict:
    if not real_publish_enabled():
        return {"ok": False, "reason": "not_launched"}
    ok, reason, payload = achievement_allowed(cur, user_id, dream_id, old_value, new_value)
    if not ok:
        return {"ok": False, "reason": reason}
    day = moscow_today()
    cur.execute(
        """
        INSERT INTO feed_posts (user_id, post_type, post_date, status, payload)
        VALUES (%s, 'achievement', %s, 'published', %s)
        ON CONFLICT (user_id, post_type, post_date) DO NOTHING
        RETURNING id
        """,
        (user_id, day, Json(payload)),
    )
    row = cur.fetchone()
    if not row:
        return {"ok": False, "reason": "day_full"}
    return {"ok": True, "id": row["id"]}


def list_own_posts(cur, user_id: int) -> list:
    cur.execute(
        """
        SELECT f.id, f.post_type, f.post_date, f.payload, f.created_at,
               u.name, u.surname
        FROM feed_posts f
        JOIN users u ON u.id = f.user_id
        WHERE f.user_id = %s AND f.status = 'published'
        ORDER BY f.created_at DESC, f.id DESC
        """,
        (user_id,),
    )
    posts = []
    for row in cur.fetchall():
        name = " ".join(part for part in ((row.get("name") or "").strip(), (row.get("surname") or "").strip()) if part) or "Участник"
        created = row["created_at"]
        posts.append({
            "id": row["id"],
            "type": row["post_type"],
            "date": row["post_date"].isoformat(),
            "created_at": created.isoformat() if created else None,
            "author": name,
            "payload": row["payload"] or {},
        })
    return posts

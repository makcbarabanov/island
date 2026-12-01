"""Демонстрационная лента. Пишет только свои таблицы.

Не вызывает сохранение показателя, decide_day и publish_achievement.
Дату с клиента не принимает.
"""
from __future__ import annotations

import json
from pathlib import Path

from psycopg2.extras import Json

from feed_demo_data import REACTIONS, RUN_ID

SEED_PATH = Path(__file__).resolve().parent / "data" / "feed_demo_dec2026.json"
MIGRATION_PATH = Path(__file__).resolve().parent / "_sql" / "mig_feed_demo.sql"

BELL_VISIBLE = {"favorite", "like", "proud", "believe", "with_you"}


def bell_keeps(kind: str) -> bool:
    """В колокольчике остаются реакции, лайк и избранное. Старые типы скрыты, не удалены."""
    return kind in BELL_VISIBLE


def apply_migration(cur) -> None:
    cur.execute(MIGRATION_PATH.read_text(encoding="utf-8"))


def _public_dream_id(cur, user_id: int, title: str):
    cur.execute(
        """
        SELECT id FROM dreams
        WHERE user_id = %s
          AND is_public IS TRUE
          AND COALESCE(archived, false) = false
          AND dream = %s
        ORDER BY id
        LIMIT 1
        """,
        (user_id, title),
    )
    row = cur.fetchone()
    return int(row["id"]) if row else None


def _with_public_dreams(cur, post: dict) -> dict:
    payload = json.loads(json.dumps(post["payload"]))
    user_id = post.get("user_id")
    if post["author_key"] == "svetlana" or not user_id:
        return payload
    if post["post_type"] == "day":
        for dream in payload.get("dreams") or []:
            dream["dream_id"] = _public_dream_id(cur, user_id, dream.get("title") or "")
    elif post["post_type"] == "event":
        payload["dream_id"] = _public_dream_id(cur, user_id, payload.get("title") or "")
    return payload


def seed_demo(cur) -> dict:
    """Включает прогон dec2026. Настоящие таблицы только читает."""
    apply_migration(cur)
    data = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    cur.execute(
        """
        INSERT INTO feed_demo_runs (run_id, enabled, label, virtual_date)
        VALUES (%s, TRUE, %s, %s)
        ON CONFLICT (run_id) DO UPDATE
            SET enabled = TRUE, label = EXCLUDED.label, virtual_date = EXCLUDED.virtual_date
        """,
        (data["run_id"], data["label"], data["virtual_date"]),
    )
    for post in data["posts"]:
        payload = _with_public_dreams(cur, post)
        cur.execute(
            """
            INSERT INTO feed_demo_posts (run_id, user_id, author_key, post_type, post_date, payload)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (run_id, author_key, post_type, post_date) DO UPDATE
                SET payload = EXCLUDED.payload, user_id = EXCLUDED.user_id
            """,
            (data["run_id"], post["user_id"], post["author_key"], post["post_type"], post["post_date"], Json(payload)),
        )
    for reaction in data["reactions"]:
        cur.execute(
            """
            SELECT id, user_id FROM feed_demo_posts
            WHERE run_id = %s AND author_key = %s AND post_type = %s AND post_date = %s
            """,
            (data["run_id"], reaction["post_author"], reaction["post_type"], reaction["post_date"]),
        )
        post = cur.fetchone()
        if not post:
            continue
        _write_reaction(cur, data["run_id"], post, int(reaction["viewer_id"]), reaction["reaction"])
    cur.execute("SELECT COUNT(*) AS n FROM feed_demo_posts WHERE run_id = %s", (data["run_id"],))
    return {"run_id": data["run_id"], "posts": int(cur.fetchone()["n"])}


def _write_reaction(cur, run_id: str, post, viewer_id: int, reaction: str) -> None:
    cur.execute(
        """
        INSERT INTO feed_demo_reactions (run_id, post_id, viewer_id, reaction)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (run_id, post_id, viewer_id, reaction) DO NOTHING
        """,
        (run_id, post["id"], viewer_id, reaction),
    )
    author_id = post.get("user_id")
    if author_id and int(author_id) != int(viewer_id):
        cur.execute(
            """
            INSERT INTO feed_demo_notices (run_id, post_id, recipient_id, actor_id, reaction)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (run_id, post_id, recipient_id, actor_id, reaction) DO NOTHING
            """,
            (run_id, post["id"], author_id, viewer_id, reaction),
        )


def _person(row) -> dict:
    if not row or row.get("user_id") is None:
        return {"name": "Остров", "avatar_path": None}
    name = " ".join(part for part in ((row.get("name") or "").strip(), (row.get("surname") or "").strip()) if part)
    return {"name": name or "Участник", "avatar_path": row.get("avatar_path")}


def list_demo(cur, viewer_id: int) -> dict:
    cur.execute(
        """
        SELECT run_id, label, virtual_date
        FROM feed_demo_runs
        WHERE run_id = %s AND enabled
        """,
        (RUN_ID,),
    )
    run = cur.fetchone()
    if not run:
        return {"enabled": False, "posts": [], "notices": []}
    cur.execute(
        """
        SELECT p.id, p.user_id, p.author_key, p.post_type, p.post_date, p.payload,
               u.name, u.surname, u.avatar_path
        FROM feed_demo_posts p
        LEFT JOIN users u ON u.id = p.user_id
        WHERE p.run_id = %s
        ORDER BY p.post_date DESC,
                 CASE p.post_type WHEN 'day' THEN 3 WHEN 'event' THEN 2 ELSE 1 END DESC,
                 p.id DESC
        """,
        (RUN_ID,),
    )
    rows = cur.fetchall()
    ids = [row["id"] for row in rows]
    counts = {}
    mine = {}
    if ids:
        cur.execute(
            """
            SELECT post_id, reaction, COUNT(*) AS n
            FROM feed_demo_reactions
            WHERE run_id = %s AND post_id = ANY(%s)
            GROUP BY post_id, reaction
            """,
            (RUN_ID, ids),
        )
        for row in cur.fetchall():
            counts.setdefault(row["post_id"], {})[row["reaction"]] = int(row["n"])
        cur.execute(
            """
            SELECT post_id, reaction FROM feed_demo_reactions
            WHERE run_id = %s AND viewer_id = %s AND post_id = ANY(%s)
            """,
            (RUN_ID, viewer_id, ids),
        )
        mine = {}
        for row in cur.fetchall():
            mine.setdefault(row["post_id"], []).append(row["reaction"])
    posts = []
    for row in rows:
        person = _person(row)
        posts.append({
            "id": row["id"],
            "type": row["post_type"],
            "date": row["post_date"].isoformat(),
            "author": person["name"],
            "avatar_path": person["avatar_path"],
            "payload": row["payload"] or {},
            "reactions": counts.get(row["id"], {}),
            "my_reactions": mine.get(row["id"], []),
        })
    cur.execute(
        """
        SELECT n.id, n.reaction, n.post_id, p.post_type, p.post_date,
               u.name, u.surname
        FROM feed_demo_notices n
        JOIN feed_demo_posts p ON p.id = n.post_id
        JOIN users u ON u.id = n.actor_id
        WHERE n.run_id = %s AND n.recipient_id = %s
        ORDER BY n.created_at DESC, n.id DESC
        """,
        (RUN_ID, viewer_id),
    )
    notices = []
    for row in cur.fetchall():
        actor = " ".join(part for part in ((row.get("name") or "").strip(), (row.get("surname") or "").strip()) if part) or "Участник"
        notices.append({
            "id": row["id"],
            "post_id": row["post_id"],
            "reaction": row["reaction"],
            "text": f"{actor}: {REACTIONS.get(row['reaction'], row['reaction'])}",
            "date": row["post_date"].isoformat(),
            "post_type": row["post_type"],
        })
    return {
        "enabled": True,
        "label": run["label"],
        "virtual_date": run["virtual_date"].isoformat(),
        "posts": posts,
        "notices": notices,
    }


def set_demo_reaction(cur, viewer_id: int, post_id: int, reaction: str) -> dict:
    if reaction not in REACTIONS:
        return {"ok": False, "reason": "unknown"}
    cur.execute(
        """
        SELECT p.id, p.user_id, p.run_id, p.post_type
        FROM feed_demo_posts p
        JOIN feed_demo_runs r ON r.run_id = p.run_id AND r.enabled
        WHERE p.id = %s AND p.run_id = %s
        """,
        (post_id, RUN_ID),
    )
    post = cur.fetchone()
    if not post:
        return {"ok": False, "reason": "missing"}
    personal = {"proud", "believe", "with_you"}
    if post["post_type"] == "news":
        if reaction != "together":
            return {"ok": False, "reason": "unknown"}
    elif reaction not in personal:
        return {"ok": False, "reason": "unknown"}
    cur.execute(
        """
        DELETE FROM feed_demo_reactions
        WHERE run_id = %s AND post_id = %s AND viewer_id = %s AND reaction = %s
        RETURNING id
        """,
        (RUN_ID, post["id"], viewer_id, reaction),
    )
    if cur.fetchone():
        cur.execute(
            """
            DELETE FROM feed_demo_notices
            WHERE run_id = %s AND post_id = %s AND actor_id = %s AND reaction = %s
            """,
            (RUN_ID, post["id"], viewer_id, reaction),
        )
        return {"ok": True, "on": False}
    _write_reaction(cur, RUN_ID, post, viewer_id, reaction)
    return {"ok": True, "on": True}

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

BELL_VISIBLE = {
    "favorite", "like", "proud", "believe", "with_you", "install_app",
    "support", "admire", "joy", "inspired", "hug", "gather", "act",
    "push", "continue", "risk", "dare", "breakthrough",
}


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


COLLECTIVE_RUN = "collective-samples"
VICTORY_SUBTITLE = (
    "Все жители отметили свои запланированные открытые шаги. "
    "Это наша общая победа!"
)
PARTIAL_SUBTITLE = (
    "Отличный результат! Мы двигаемся, поддерживаем друг друга "
    "и продолжаем делать мечты ближе."
)


def collective_sample_rows() -> list:
    """Два образца коллективного итога. Числа условные, в расчёт ночи не входят."""
    shared = {"dreams": 28, "steps_done": 76, "steps_total": 100}
    victory = {
        "author_key": "island-victory",
        "post_date": "2026-12-02",
        "payload": {
            "author": "Остров",
            "kind": "Новости Острова",
            "image": "/assets/ui/feed-day-victory.png",
            "collective": {
                "mode": "victory",
                "title": "Сегодня на Острове праздник!",
                "subtitle": VICTORY_SUBTITLE,
                "participants_done": 12,
                "participants_total": 12,
                **shared,
            },
        },
    }
    partial = {
        "author_key": "island-partial",
        "post_date": "2026-12-02",
        "payload": {
            "author": "Остров",
            "kind": "Новости Острова",
            "image": "/assets/ui/feed-day-partial.png",
            "collective": {
                "mode": "partial",
                "title": "Сегодня 7 из 10 жителей отметили свой день!",
                "subtitle": PARTIAL_SUBTITLE,
                "participants_done": 7,
                "participants_total": 10,
                **shared,
            },
        },
    }
    return [victory, partial]


def seed_collective_samples(cur) -> dict:
    """Включает только прогон образцов. Другой включённый прогон не выключает и feed_posts не трогает."""
    apply_migration(cur)
    cur.execute(
        """
        SELECT run_id FROM feed_demo_runs
        WHERE enabled IS TRUE AND run_id <> %s
        """,
        (COLLECTIVE_RUN,),
    )
    other = cur.fetchone()
    if other:
        return {"ok": False, "reason": "other_run", "run_id": other["run_id"]}
    cur.execute("SELECT COUNT(*) AS n FROM feed_posts")
    before = int(cur.fetchone()["n"])
    cur.execute(
        """
        INSERT INTO feed_demo_runs (run_id, enabled, label, virtual_date)
        VALUES (%s, TRUE, %s, %s)
        ON CONFLICT (run_id) DO UPDATE
            SET enabled = TRUE, label = EXCLUDED.label, virtual_date = EXCLUDED.virtual_date
        """,
        (COLLECTIVE_RUN, "Образцы коллективного итога", "2026-12-02"),
    )
    for row in collective_sample_rows():
        cur.execute(
            """
            INSERT INTO feed_demo_posts (run_id, user_id, author_key, post_type, post_date, payload)
            VALUES (%s, NULL, %s, 'news', %s, %s)
            ON CONFLICT (run_id, author_key, post_type, post_date) DO UPDATE
                SET payload = EXCLUDED.payload, user_id = NULL
            """,
            (COLLECTIVE_RUN, row["author_key"], row["post_date"], Json(row["payload"])),
        )
    cur.execute("SELECT COUNT(*) AS n FROM feed_posts")
    after = int(cur.fetchone()["n"])
    if after != before:
        raise RuntimeError("образцы изменили число реальных постов")
    cur.execute("SELECT COUNT(*) AS n FROM feed_demo_posts WHERE run_id = %s", (COLLECTIVE_RUN,))
    return {"ok": True, "run_id": COLLECTIVE_RUN, "posts": int(cur.fetchone()["n"])}


def list_collective_samples(cur, viewer_id: int) -> list:
    """Образцы для обычной ленты. Пустой список, если прогона нет. Реальные посты не читает."""
    cur.execute("SAVEPOINT collective_samples")
    try:
        cur.execute(
            """
            SELECT 1 FROM feed_demo_runs
            WHERE run_id = %s AND enabled IS TRUE
            """,
            (COLLECTIVE_RUN,),
        )
        if not cur.fetchone():
            cur.execute("RELEASE SAVEPOINT collective_samples")
            return []
        cur.execute(
            """
            SELECT id, post_type, post_date, payload
            FROM feed_demo_posts
            WHERE run_id = %s
            ORDER BY CASE author_key WHEN 'island-victory' THEN 0 ELSE 1 END, id
            """,
            (COLLECTIVE_RUN,),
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
                (COLLECTIVE_RUN, ids),
            )
            for row in cur.fetchall():
                counts.setdefault(row["post_id"], {})[row["reaction"]] = int(row["n"])
            cur.execute(
                """
                SELECT post_id, reaction FROM feed_demo_reactions
                WHERE run_id = %s AND viewer_id = %s AND post_id = ANY(%s)
                """,
                (COLLECTIVE_RUN, viewer_id, ids),
            )
            for row in cur.fetchall():
                mine.setdefault(row["post_id"], []).append(row["reaction"])
        posts = []
        for row in rows:
            posts.append({
                "id": row["id"],
                "type": row["post_type"],
                "date": row["post_date"].isoformat(),
                "author": "Остров",
                "avatar_path": None,
                "demo": True,
                "payload": row["payload"] or {},
                "reactions": counts.get(row["id"], {}),
                "my_reactions": mine.get(row["id"], []),
            })
        cur.execute("RELEASE SAVEPOINT collective_samples")
        return posts
    except Exception:
        cur.execute("ROLLBACK TO SAVEPOINT collective_samples")
        return []


DAY_FINALE_RUN = "day-finale-samples"
DAY_FINALE_IMAGE = "/assets/ui/feed-day-path.png"
DAY_FINALE_USER_ID = 1


def finale_summary(groups: list) -> dict:
    """Снимок уже собранного дня: выполненные шаги в числителе, все шаги в знаменателе."""
    done = 0
    total = 0
    for dream in groups:
        for step in dream.get("steps") or []:
            total += 1
            if step.get("completed"):
                done += 1
    return {"done": done, "total": total, "dreams": len(groups)}


def finale_payload(groups: list) -> dict:
    """Снимок дня для демо А4. Новый пост не создаёт."""
    return {
        "demo_label": "ДЕМО А4",
        "day_finale": "a4",
        "image": DAY_FINALE_IMAGE,
        "summary": finale_summary(groups),
        "dreams": json.loads(json.dumps(groups)),
    }


def choose_finale_day(cur, user_id: int = DAY_FINALE_USER_ID):
    """Открытый день жителя с наибольшим числом шагов, не позже сегодняшней Москвы."""
    cur.execute(
        """
        SELECT s.deadline AS day
        FROM dreams d
        JOIN dreams_steps s ON s.dream_id = d.id
        WHERE d.user_id = %s
          AND d.is_public IS TRUE
          AND COALESCE(d.archived, false) = false
          AND COALESCE(s.deleted, false) = false
          AND s.deadline <= (NOW() AT TIME ZONE 'Europe/Moscow')::date
        GROUP BY s.deadline
        ORDER BY COUNT(*) DESC, s.deadline DESC
        LIMIT 1
        """,
        (user_id,),
    )
    row = cur.fetchone()
    return row["day"] if row else None


def seed_day_finale_samples(cur) -> dict:
    """Обновляет тот же демопост до А4. Реальные посты не пишет."""
    from feed_core import day_groups

    apply_migration(cur)
    cur.execute(
        """
        SELECT run_id FROM feed_demo_runs
        WHERE enabled IS TRUE AND run_id <> %s
        """,
        (DAY_FINALE_RUN,),
    )
    other = cur.fetchone()
    if other:
        return {"ok": False, "reason": "other_run", "run_id": other["run_id"]}
    day = choose_finale_day(cur)
    if day is None:
        return {"ok": False, "reason": "no_steps"}
    groups = day_groups(cur, DAY_FINALE_USER_ID, day)
    if not groups:
        return {"ok": False, "reason": "no_steps"}
    cur.execute("SELECT COUNT(*) AS n FROM feed_posts")
    before = int(cur.fetchone()["n"])
    summary = finale_summary(groups)
    cur.execute(
        """
        INSERT INTO feed_demo_runs (run_id, enabled, label, virtual_date)
        VALUES (%s, TRUE, %s, %s)
        ON CONFLICT (run_id) DO UPDATE
            SET enabled = TRUE, label = EXCLUDED.label, virtual_date = EXCLUDED.virtual_date
        """,
        (DAY_FINALE_RUN, "Финал дня в пути А4", day),
    )
    cur.execute(
        """
        SELECT COUNT(*) AS n
        FROM feed_demo_reactions r
        JOIN feed_demo_posts p ON p.id = r.post_id
        WHERE p.run_id = %s AND p.author_key = 'day-finale-b'
        """,
        (DAY_FINALE_RUN,),
    )
    removed_reactions = int(cur.fetchone()["n"])
    cur.execute(
        """
        DELETE FROM feed_demo_posts
        WHERE run_id = %s AND author_key = 'day-finale-b'
        """,
        (DAY_FINALE_RUN,),
    )
    removed_b = cur.rowcount
    cur.execute(
        """
        INSERT INTO feed_demo_posts (run_id, user_id, author_key, post_type, post_date, payload)
        VALUES (%s, %s, 'day-finale-a', 'day', %s, %s)
        ON CONFLICT (run_id, author_key, post_type, post_date) DO UPDATE
            SET payload = EXCLUDED.payload, user_id = EXCLUDED.user_id
        """,
        (
            DAY_FINALE_RUN,
            DAY_FINALE_USER_ID,
            day,
            Json(finale_payload(groups)),
        ),
    )
    cur.execute("SELECT COUNT(*) AS n FROM feed_posts")
    after = int(cur.fetchone()["n"])
    if after != before:
        raise RuntimeError("образцы финала изменили число реальных постов")
    cur.execute("SELECT COUNT(*) AS n FROM feed_demo_posts WHERE run_id = %s", (DAY_FINALE_RUN,))
    return {
        "ok": True,
        "run_id": DAY_FINALE_RUN,
        "day": day.isoformat(),
        "posts": int(cur.fetchone()["n"]),
        "dreams": summary["dreams"],
        "steps_done": summary["done"],
        "steps_total": summary["total"],
        "removed_b": removed_b,
        "removed_reactions": removed_reactions,
        "feed_posts": after,
    }


def list_day_finale_samples(cur, viewer_id: int) -> list:
    """Образцы финала для обычной ленты. Пустой список, если прогона нет."""
    cur.execute("SAVEPOINT day_finale_samples")
    try:
        cur.execute(
            """
            SELECT 1 FROM feed_demo_runs
            WHERE run_id = %s AND enabled IS TRUE
            """,
            (DAY_FINALE_RUN,),
        )
        if not cur.fetchone():
            cur.execute("RELEASE SAVEPOINT day_finale_samples")
            return []
        cur.execute(
            """
            SELECT p.id, p.user_id, p.post_type, p.post_date, p.payload,
                   u.name, u.surname, u.avatar_path
            FROM feed_demo_posts p
            LEFT JOIN users u ON u.id = p.user_id
            WHERE p.run_id = %s
            ORDER BY p.author_key, p.id
            """,
            (DAY_FINALE_RUN,),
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
                (DAY_FINALE_RUN, ids),
            )
            for row in cur.fetchall():
                counts.setdefault(row["post_id"], {})[row["reaction"]] = int(row["n"])
            cur.execute(
                """
                SELECT post_id, reaction FROM feed_demo_reactions
                WHERE run_id = %s AND viewer_id = %s AND post_id = ANY(%s)
                """,
                (DAY_FINALE_RUN, viewer_id, ids),
            )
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
                "demo": True,
                "payload": row["payload"] or {},
                "reactions": counts.get(row["id"], {}),
                "my_reactions": mine.get(row["id"], []),
            })
        cur.execute("RELEASE SAVEPOINT day_finale_samples")
        return posts
    except Exception:
        cur.execute("ROLLBACK TO SAVEPOINT day_finale_samples")
        return []


def remove_day_finale_samples(cur) -> dict:
    """Удаляет только прогон финала. Реальные посты не трогает."""
    cur.execute("SELECT COUNT(*) AS n FROM feed_posts")
    before = int(cur.fetchone()["n"])
    cur.execute(
        """
        DELETE FROM feed_demo_runs
        WHERE run_id = %s
        RETURNING run_id
        """,
        (DAY_FINALE_RUN,),
    )
    deleted = cur.fetchall()
    cur.execute("SELECT COUNT(*) AS n FROM feed_posts")
    after = int(cur.fetchone()["n"])
    if after != before:
        raise RuntimeError("удаление финала изменило число реальных постов")
    return {"ok": True, "deleted": len(deleted), "feed_posts": after}


def remove_collective_samples(cur) -> dict:
    """Удаляет только прогон образцов. Реакции и заметки уходят вместе с ним. feed_posts не трогает."""
    cur.execute("SELECT COUNT(*) AS n FROM feed_posts")
    before = int(cur.fetchone()["n"])
    cur.execute(
        """
        DELETE FROM feed_demo_runs
        WHERE run_id = %s
        RETURNING run_id
        """,
        (COLLECTIVE_RUN,),
    )
    deleted = cur.fetchall()
    cur.execute("SELECT COUNT(*) AS n FROM feed_posts")
    after = int(cur.fetchone()["n"])
    if after != before:
        raise RuntimeError("удаление образцов изменило число реальных постов")
    return {"ok": True, "deleted": len(deleted), "feed_posts": after}


def set_demo_reaction(cur, viewer_id: int, post_id: int, reaction: str) -> dict:
    if reaction not in REACTIONS:
        return {"ok": False, "reason": "unknown"}
    cur.execute(
        """
        SELECT p.id, p.user_id, p.run_id, p.post_type
        FROM feed_demo_posts p
        JOIN feed_demo_runs r ON r.run_id = p.run_id AND r.enabled
        WHERE p.id = %s AND p.run_id = ANY(%s)
        """,
        (post_id, [RUN_ID, COLLECTIVE_RUN, DAY_FINALE_RUN]),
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
        (post["run_id"], post["id"], viewer_id, reaction),
    )
    if cur.fetchone():
        cur.execute(
            """
            DELETE FROM feed_demo_notices
            WHERE run_id = %s AND post_id = %s AND actor_id = %s AND reaction = %s
            """,
            (post["run_id"], post["id"], viewer_id, reaction),
        )
        return {"ok": True, "on": False}
    _write_reaction(cur, post["run_id"], post, viewer_id, reaction)
    return {"ok": True, "on": True}

#!/usr/bin/env python3
"""Восстановить пропущенные «Новости Острова» за указанные даты.

Использует штатный publish_collective_day, не дублирует slug,
ставит created_at на 23:59:01 МСК дня и пересчитывает residents_new_24h
на этот момент (не на «сейчас»).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

_env_file = _project_root / ".env"
MOSCOW = ZoneInfo("Europe/Moscow")


def _load_env_simple(path: Path) -> None:
    raw = path.read_text(encoding="utf-8", errors="replace")
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("export "):
            s = s[7:].strip()
        if "=" not in s:
            continue
        key, _, val = s.partition("=")
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        if key and key not in os.environ:
            os.environ[key] = val


if _env_file.exists():
    try:
        from dotenv import load_dotenv

        load_dotenv(_env_file)
    except ImportError:
        _load_env_simple(_env_file)


def _as_of(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, 23, 59, 1, tzinfo=MOSCOW)


def restore_day(cur, day: date) -> dict:
    from feed_core import collective_slug, ensure_feed_posts, prepare_real_feed, publish_collective_day

    ensure_feed_posts(cur)
    prepare_real_feed(cur)
    slug = collective_slug(day)
    cur.execute(
        "SELECT id FROM feed_posts WHERE post_type = 'news' AND payload->>'slug' = %s",
        (slug,),
    )
    if cur.fetchone():
        return {"day": day.isoformat(), "result": "already", "slug": slug}

    result = publish_collective_day(cur, day)
    if result != "created":
        return {"day": day.isoformat(), "result": result, "slug": slug}

    as_of = _as_of(day)
    cur.execute(
        """
        SELECT COUNT(*) AS n
        FROM users
        WHERE created_at > %s - INTERVAL '24 hours'
          AND created_at <= %s
        """,
        (as_of, as_of),
    )
    new_24h = int((cur.fetchone() or {}).get("n") or 0)
    cur.execute(
        """
        UPDATE feed_posts
        SET created_at = %s,
            payload = jsonb_set(
                payload,
                '{collective,residents_new_24h}',
                to_jsonb(%s::int),
                true
            )
        WHERE post_type = 'news' AND payload->>'slug' = %s
        RETURNING id, created_at,
                  payload->'collective'->>'title' AS title,
                  payload->'collective'->>'participants_done' AS done,
                  payload->'collective'->>'participants_total' AS total,
                  payload->'collective'->>'residents_new_24h' AS new_24h
        """,
        (as_of, new_24h, slug),
    )
    row = cur.fetchone() or {}
    return {
        "day": day.isoformat(),
        "result": "created",
        "slug": slug,
        "id": row.get("id"),
        "created_at": str(row.get("created_at")),
        "title": row.get("title"),
        "done": row.get("done"),
        "total": row.get("total"),
        "residents_new_24h": row.get("new_24h"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--days",
        nargs="+",
        required=True,
        help="Даты YYYY-MM-DD",
    )
    parser.add_argument("--apply", action="store_true", help="Записать в БД")
    args = parser.parse_args()
    days = [date.fromisoformat(item) for item in args.days]

    import psycopg2
    from psycopg2.extras import RealDictCursor

    kw = dict(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT") or 5432),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASS"),
        dbname=os.getenv("DB_NAME"),
    )
    sslmode = (os.getenv("DB_SSLMODE") or os.getenv("DB_SSLMOE") or "").strip()
    if sslmode:
        kw["sslmode"] = sslmode
    conn = psycopg2.connect(**kw)
    reports = []
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            for day in days:
                reports.append(restore_day(cur, day))
        if args.apply:
            conn.commit()
        else:
            conn.rollback()
        print(json.dumps({"apply": bool(args.apply), "reports": reports}, ensure_ascii=False, indent=2))
        bad = [r for r in reports if r.get("result") not in {"created", "already"}]
        return 1 if bad else 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())

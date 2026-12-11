#!/usr/bin/env python3
"""Дописать fulfilled_dreams_total в payload коллективных новостей.

N = DISTINCT dream_id с source=owner_confirmed до конца post_date (МСК).
Не меняет остальные поля payload. По умолчанию dry-run.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

_env_file = _project_root / ".env"


def _load_env_simple(path: Path) -> None:
    if not path.is_file():
        return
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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Записать изменения")
    parser.add_argument(
        "--slug-prefix",
        default="island-day-",
        help="Префикс slug новостей",
    )
    args = parser.parse_args()
    _load_env_simple(_env_file)

    import psycopg2
    from psycopg2.extras import Json, RealDictCursor

    from fulfillment_core import total_unique_count

    kw = dict(
        host=os.environ["DB_HOST"],
        port=os.environ.get("DB_PORT", "5432"),
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASS"],
        sslmode=os.environ.get("DB_SSLMODE") or os.environ.get("DB_SSLMOE") or "prefer",
        cursor_factory=RealDictCursor,
    )
    conn = psycopg2.connect(**kw)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT id, post_date, payload
            FROM feed_posts
            WHERE post_type = 'news'
              AND status = 'published'
              AND payload->>'slug' LIKE %s
            ORDER BY post_date, id
            """,
            (args.slug_prefix + "%",),
        )
        rows = cur.fetchall()
        updated = 0
        for row in rows:
            payload = row["payload"] or {}
            collective = dict(payload.get("collective") or {})
            day = row["post_date"]
            if isinstance(day, str):
                day = date.fromisoformat(day)
            total = total_unique_count(cur, day)
            before = collective.get("fulfilled_dreams_total")
            if before == total:
                print(f"id={row['id']} {day} already N={total}")
                continue
            collective["fulfilled_dreams_total"] = total
            payload = dict(payload)
            payload["collective"] = collective
            print(f"id={row['id']} {day} N: {before!r} -> {total}")
            if args.apply:
                cur.execute(
                    "UPDATE feed_posts SET payload = %s WHERE id = %s",
                    (Json(payload), row["id"]),
                )
                updated += 1
        if args.apply:
            conn.commit()
            print(f"updated={updated}")
        else:
            print("dry-run (pass --apply to write)")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

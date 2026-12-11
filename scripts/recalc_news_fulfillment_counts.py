#!/usr/bin/env python3
"""Пересчёт fulfilled_dreams / fulfilled_dreams_total в коллективных новостях.

Критерий PL-20261212-TASK6-04: события поштучно (owner_confirmed + legacy
владельца). Остальные поля payload не меняются. По умолчанию dry-run.
"""
from __future__ import annotations

import argparse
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
    parser.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--slugs",
        nargs="*",
        default=["island-day-2026-12-10", "island-day-2026-12-11"],
        help="Какие slug пересчитать (по умолчанию 10 и 11.12.2026)",
    )
    args = parser.parse_args()
    _load_env_simple(_env_file)

    import psycopg2
    from psycopg2.extras import Json, RealDictCursor

    from fulfillment_core import daily_count, total_event_count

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
        for slug in args.slugs:
            cur.execute(
                """
                SELECT id, post_date, payload
                FROM feed_posts
                WHERE post_type = 'news' AND payload->>'slug' = %s
                ORDER BY id
                """,
                (slug,),
            )
            row = cur.fetchone()
            if not row:
                print(f"missing {slug}")
                continue
            day = row["post_date"]
            if isinstance(day, str):
                day = date.fromisoformat(day)
            payload = dict(row["payload"] or {})
            collective = dict(payload.get("collective") or {})
            t = daily_count(cur, day)
            n = total_event_count(cur, day)
            before_t = collective.get("fulfilled_dreams")
            before_n = collective.get("fulfilled_dreams_total")
            print(f"{slug} id={row['id']} T {before_t!r}->{t} N {before_n!r}->{n}")
            if before_t == t and before_n == n:
                continue
            collective["fulfilled_dreams"] = t
            collective["fulfilled_dreams_total"] = n
            payload["collective"] = collective
            if args.apply:
                cur.execute(
                    "UPDATE feed_posts SET payload = %s WHERE id = %s",
                    (Json(payload), row["id"]),
                )
        if args.apply:
            conn.commit()
            print("applied")
        else:
            print("dry-run (pass --apply to write)")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

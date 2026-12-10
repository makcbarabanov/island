#!/usr/bin/env python3
"""Существующее задание 23:59: формирует итог в 23:59:59 по Москве."""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

_env_file = _project_root / ".env"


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


def main() -> int:
    now = datetime.now(ZoneInfo("Europe/Moscow"))
    if now.hour != 23 or now.minute < 59:
        print(f"skip feed day tz=Europe/Moscow now={now.strftime('%H:%M')}")
        return 0
    import psycopg2
    from psycopg2.extras import RealDictCursor
    from feed_core import ensure_feed_posts, prepare_real_feed, publish_due_day_posts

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
    try:
        # Connect before waiting, but hold no transaction/table locks while
        # waiting for the approved second. Cron remains the existing job.
        target=now.replace(second=59,microsecond=0)
        delay=(target-datetime.now(ZoneInfo('Europe/Moscow'))).total_seconds()
        if delay>0:
            time.sleep(delay)
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            ensure_feed_posts(cur)
            prepare_real_feed(cur)
            created = publish_due_day_posts(cur, day=now.date())
        conn.commit()
        print(
            "OK feed day tz=Europe/Moscow "
            f"date={now.date().isoformat()} "
            f"personal={created.get('personal', 0)} collective={created.get('collective')}"
        )
        return 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())

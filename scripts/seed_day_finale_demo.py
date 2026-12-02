#!/usr/bin/env python3
"""Кладёт два образца финала «Мой день в пути» в демо-таблицы.

Читает открытый день Макса и не пишет реальные посты, шаги и мечты.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

_env_file = _project_root / ".env"


def _load_env_simple(path: Path) -> None:
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        if s.startswith("export "):
            s = s[7:].strip()
        key, _, val = s.partition("=")
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        if key.strip() and key.strip() not in os.environ:
            os.environ[key.strip()] = val


if _env_file.exists():
    try:
        from dotenv import load_dotenv
        load_dotenv(_env_file)
    except ImportError:
        _load_env_simple(_env_file)


def main() -> int:
    import psycopg2
    from psycopg2.extras import RealDictCursor
    from feed_demo import seed_day_finale_samples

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
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            result = seed_day_finale_samples(cur)
        if not result.get("ok"):
            conn.rollback()
            print(f"skip day finale reason={result.get('reason')} run={result.get('run_id')}")
            return 1
        conn.commit()
        print(
            "OK day finale"
            f" run={result['run_id']}"
            f" day={result['day']}"
            f" posts={result['posts']}"
            f" dreams={result['dreams']}"
            f" steps={result['steps_done']}/{result['steps_total']}"
            f" removed_b={result['removed_b']}"
            f" removed_reactions={result['removed_reactions']}"
            f" feed_posts={result['feed_posts']}"
        )
        return 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())

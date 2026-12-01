#!/usr/bin/env python3
"""Публикует один утверждённый приветственный пост.

Общий шлюз FEED_REAL_PUBLISH не включает и ночное задание не трогает.
Повторный запуск возвращает уже созданную строку.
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
    import psycopg2
    from psycopg2.extras import RealDictCursor
    from feed_core import publish_welcome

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
            result = publish_welcome(cur)
        conn.commit()
        print(f"OK welcome already={result['already']} id={result['id']}")
        return 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Включает демонстрационный прогон dec2026. Настоящие мечты только читает."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if not os.getenv("DB_SSLMODE") and os.getenv("DB_SSLMOE"):
    os.environ["DB_SSLMODE"] = os.environ["DB_SSLMOE"]

from feed_demo import seed_demo
from main import get_db_connection


def main() -> None:
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            result = seed_demo(cur)
        conn.commit()
    finally:
        conn.close()
    print(f"DEMO_SEEDED {result['run_id']} posts={result['posts']}")


if __name__ == "__main__":
    main()

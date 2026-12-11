#!/usr/bin/env python3
"""Устарело: используйте scripts/recalc_news_fulfillment_counts.py

Критерий PL-20261212-TASK6-04 — события поштучно (не DISTINCT dream_id).
"""
from __future__ import annotations
import runpy
import sys
from pathlib import Path

print("delegating to recalc_news_fulfillment_counts.py", file=sys.stderr)
sys.argv[0] = "recalc_news_fulfillment_counts.py"
runpy.run_path(str(Path(__file__).with_name("recalc_news_fulfillment_counts.py")), run_name="__main__")

"""Compares catalog/index.yaml + catalog/tables/*.yaml against live Snowflake schema."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from catalog.drift_check import check_drift
from catalog.loader import load_all_tables, load_index
from config import Settings
from snowflake_client import SnowflakeClient

if __name__ == "__main__":
    index = load_index()
    tables = load_all_tables()
    client = SnowflakeClient(Settings())

    result = check_drift(client, index, tables)

    for w in result.warnings:
        print(f"WARN: {w}")
    for e in result.errors:
        print(f"ERROR: {e}")

    if not result.ok:
        print(f"\nDrift check FAILED: {len(result.errors)} error(s).")
        sys.exit(1)
    print(f"\nDrift check clean ({len(result.warnings)} warning(s)).")

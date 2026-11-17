"""Verify Snowflake connectivity: prints current user, role, warehouse, database, schema."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import Settings
from snowflake_client import SnowflakeClient

if __name__ == "__main__":
    settings = Settings()
    client = SnowflakeClient(settings)
    cur = client.execute(
        "SELECT CURRENT_USER() AS user, CURRENT_ROLE() AS role, "
        "CURRENT_WAREHOUSE() AS warehouse, CURRENT_DATABASE() AS database, "
        "CURRENT_SCHEMA() AS schema"
    )
    row = cur.fetchone()
    print(row)

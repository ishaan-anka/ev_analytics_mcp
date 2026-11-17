"""Generates skeleton catalog/tables/<TABLE>.yaml files (names + types as comments)
for every table listed in index.yaml that doesn't have one yet, for you to fill in.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from catalog.loader import TABLES_DIR, load_index
from config import Settings
from snowflake_client import SnowflakeClient

if __name__ == "__main__":
    index = load_index()
    client = SnowflakeClient(Settings())
    cur = client.execute(
        f"SELECT TABLE_NAME, COLUMN_NAME, DATA_TYPE FROM {index.database}.INFORMATION_SCHEMA.COLUMNS "
        f"WHERE TABLE_SCHEMA = %(schema)s ORDER BY TABLE_NAME, ORDINAL_POSITION",
        {"schema": index.schema_name},
    )
    columns_by_table: dict[str, list[tuple[str, str]]] = {}
    for row in cur.fetchall():
        columns_by_table.setdefault(row["TABLE_NAME"], []).append(
            (row["COLUMN_NAME"], row["DATA_TYPE"])
        )

    for table in index.tables:
        out_path = TABLES_DIR / f"{table.name}.yaml"
        if out_path.exists():
            continue
        columns = columns_by_table.get(table.name, [])
        lines = [f"name: {table.name}", "grain: TODO", "columns:"]
        for col_name, data_type in columns:
            lines.append(f"  - name: {col_name}  # {data_type}")
            lines.append("    meaning: TODO")
        out_path.write_text("\n".join(lines) + "\n")
        print(f"wrote {out_path}")

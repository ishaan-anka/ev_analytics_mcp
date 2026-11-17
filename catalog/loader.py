"""Loaders for the catalog YAMLs, plus helpers built on top of them."""

from pathlib import Path

import yaml

from catalog.models import IndexDoc, SavedQuery, SavedQueryParam, TableDoc

CATALOG_DIR = Path(__file__).parent
INDEX_PATH = CATALOG_DIR / "index.yaml"
TABLES_DIR = CATALOG_DIR / "tables"
SAVED_QUERIES_PATH = CATALOG_DIR / "saved_queries.yaml"


def load_index(path: Path = INDEX_PATH) -> IndexDoc:
    data = yaml.safe_load(path.read_text())
    return IndexDoc.model_validate(data)


def load_table(path: Path) -> TableDoc:
    data = yaml.safe_load(path.read_text())
    return TableDoc.model_validate(data)


def load_all_tables(dir_: Path = TABLES_DIR) -> dict[str, TableDoc]:
    tables = {}
    for path in sorted(dir_.glob("*.yaml")):
        table = load_table(path)
        tables[table.name] = table
    return tables


def load_saved_queries(path: Path = SAVED_QUERIES_PATH) -> list[SavedQuery]:
    data = yaml.safe_load(path.read_text()) or []
    return [SavedQuery.model_validate(q) for q in data]


def build_allowlist(index: IndexDoc) -> set[str]:
    """Fully-qualified EV_PROD.GOLD.<TABLE> names for every table in index.yaml."""
    return {
        f"{index.database}.{index.schema_name}.{t.name}".upper() for t in index.tables
    }


_DUMMY_VALUES = {"int": "1", "float": "1.0", "str": "'x'", "bool": "TRUE"}


def render_for_guard(sql: str, params: dict[str, SavedQueryParam]) -> str:
    """Substitute %(name)s bind placeholders with dummy typed literals so the
    SQL guard (which needs parseable SQL) can validate the query's structure
    at startup. Real execution binds actual values via the connector instead."""
    rendered = sql
    for name, param in params.items():
        rendered = rendered.replace(f"%({name})s", _DUMMY_VALUES[param.type])
    return rendered

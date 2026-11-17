"""Pydantic models for the catalog YAMLs. See CLAUDE.md section 7."""

from typing import Literal

from pydantic import BaseModel, Field


class KnownIssue(BaseModel):
    id: str
    summary: str


class TableSummary(BaseModel):
    name: str
    summary: str
    use_for: str


class IndexDoc(BaseModel):
    """catalog/index.yaml — always loaded first."""

    database: str
    schema_name: str = Field(alias="schema")
    global_rules: list[str] = []
    known_issues: list[KnownIssue] = []
    tables: list[TableSummary]

    model_config = {"populate_by_name": True}


class ColumnDoc(BaseModel):
    name: str
    meaning: str
    values: list[str] | None = None
    encrypted: bool = False


class ExampleQuery(BaseModel):
    question: str
    sql: str


class TableDoc(BaseModel):
    """catalog/tables/<TABLE>.yaml — one file per gold table."""

    name: str
    grain: str
    columns: list[ColumnDoc]
    rules: list[str] = []
    known_issues: list[str] = []
    examples: list[ExampleQuery] = []


class SavedQueryParam(BaseModel):
    type: Literal["int", "float", "str", "bool"]
    default: int | float | str | bool | None = None
    required: bool = False
    min: float | None = None
    max: float | None = None


class SavedQuery(BaseModel):
    """One entry in catalog/saved_queries.yaml."""

    name: str
    description: str
    params: dict[str, SavedQueryParam] = {}
    sql: str

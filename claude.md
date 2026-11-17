# Project: Anka EV Analytics MCP Server

## 1. Goal
A custom MCP server in Python that lets Claude answer business questions about EV operations from Snowflake (EV_PROD.GOLD). Claude writes SQL only when needed; the server supplies business context on demand, a library of verified saved queries, and read-only query execution behind strict guardrails. End user: Anka's CEO, via Claude as a connector once deployed on Azure.

Guiding principle: get it working end to end, then make it better.

## 2. About me and how to work with me
- I'm a data engineer (strong in SQL/Snowflake/Python data work), new to building MCP servers, Docker, auth and cloud deployment. This is a learning project.
- Before creating, editing or deleting any file, tell me what you plan to do and wait for my go-ahead.
- Work one phase at a time (section 11). Start each phase with a short plan; end it by explaining what you built, why, and the key concepts, then stop for my review.
- Simple, readable code over clever code. Comment the "why", not the "what".
- For real design choices, give me options with pros/cons and a recommendation.

## 3. Background: what the MVP taught us
We ran an MVP with the open-source Snowflake-Labs/mcp server (v1.4.2, Apache 2.0, now deprecated) plus a static query guide in a Claude Desktop Project. It worked and the numbers matched hand-written SQL. Lessons this build must address:
- **Context drives accuracy.** Without definitions, Claude averaged row-level percentages (wrong) and invented its own groupings. With the guide, answers were correct.
- **Result size drives cost.** One unbounded GROUP BY flooded the context. Every tool result must be capped and aggregated.
- **Tool descriptions are prompts.** The MVP's tool said "DML and DDL supported", which was misleading. Ours must describe exactly what is allowed.
- **Sessions expire after ~4h idle.** Use client_session_keep_alive and reconnect once automatically on an expired-token error.
- You may read the Snowflake-Labs code for ideas. If you copy any of it, keep the Apache 2.0 license notice and attribution in that file.

Source material is in `docs/source/`: `ev_query_guide.md` (the verified MVP guide: table routing, rules, known data issues, 8 SQL queries verified on EV_PROD) and the gold-layer design doc export. Where they disagree, the query guide wins: it was verified against prod data.

## 4. Hard constraints
- **No Snowflake Cortex** (disabled at Anka for cost). Claude does text-to-SQL; Snowflake runs plain SQL only.
- **Read-only.** Only single SELECT statements (including WITH/CTEs and UNIONs). Never DDL, DML, or procedural SQL.
- **Blocked before Snowflake.** Every query (Claude-written and saved) passes the SQL guard in the server before execution. Rejected queries never reach Snowflake. The read-only Snowflake role is the backstop, never the only layer.
- **Approved tables only:** tables listed in `catalog/index.yaml`, in EV_PROD.GOLD. Never silver, raw or other schemas.
- **No secrets in the repo.** Config from env / git-ignored `.env`; private key outside the repo (Azure Key Vault in production); never in the Docker image.
- **You never run admin SQL.** You write SQL files; I run them.
- **Never write to stdout in stdio mode** except through the MCP SDK. Log to stderr/files.

## 5. Tech stack
Python 3.11+ with `uv`; `mcp[cli]` (official SDK, `FastMCP`); `snowflake-connector-python` (key-pair auth); `sqlglot` (dialect "snowflake"); `pyyaml` + `pydantic`; `pydantic-settings`; `pytest`; Docker (Phase 4); Azure (Phase 6).

## 6. Snowflake setup (current state + changes, in `sql/setup.sql`, run by me)
Already exists (codify it, with IF NOT EXISTS, so the setup is reproducible):
- Service user `MCP_SVC_USER`: TYPE = SERVICE, key-pair auth, DEFAULT_SECONDARY_ROLES = () (secondary roles off: important, otherwise the session inherits other roles' access).
- Role `MCP_TEST_ROLE`: USAGE on EV_PROD + EV_PROD.GOLD, SELECT on all/future tables and views in EV_PROD.GOLD (also has EV_TEST.GOLD).
Changes to propose:
- New role `MCP_READONLY_ROLE` with EV_PROD.GOLD access only, replacing MCP_TEST_ROLE for the service user.
- Dedicated warehouse `MCP_WH`: XSMALL, AUTO_SUSPEND = 60, AUTO_RESUME, INITIALLY_SUSPENDED, plus a resource monitor with a monthly credit quota (I choose the number). Currently using the shared RCM_APP_WH.
- Verification queries, run with `USE SECONDARY ROLES NONE` (otherwise my own roles leak into the check).

## 7. Catalog: dynamic context loading
Claude loads only what each question needs. One source of truth, which also serves as our data dictionary.

```
catalog/
├── index.yaml            # always loaded first: small
├── tables/
│   ├── FCT_APPOINTMENT.yaml
│   ├── DIM_CLIENT.yaml
│   └── ...               # one file per gold table
└── saved_queries.yaml    # verified, parameterized SQL
```

**index.yaml**: database/schema, global business rules, global known data issues, and per table a one-line summary, grain, and "use for".
```yaml
database: EV_PROD
schema: GOLD
global_rules:
  - Percentages are ratios of summed counts; never average row-level percentages.
known_issues:
  - id: backfill_2026_09_18
    summary: ~148k historical rows loaded 2026-09-18 (IMPORT_ID null); exclude from rates, shares, trends, SLA, backlog.
tables:
  - name: FCT_APPOINTMENT
    summary: One row per appointment in its current state.
    use_for: inflow, completions, turnaround, SLA, escalations, backlog, visit types
```

**tables/<TABLE>.yaml**: grain, columns (meaning, actual values for label columns, encrypted flag if relevant), table-specific rules and known issues, and 1–3 example questions with SQL.
```yaml
name: FCT_APPOINTMENT
grain: One row per appointment, current state.
columns:
  - name: CREATED_DATE
    meaning: Inflow date (UTC). Default date for "when" questions.
  - name: AUTOMATION_STATUS_LABEL
    meaning: Automation outcome.
    values: [Not Applicable, Partial, Full]
known_issues: [backfill_2026_09_18]
examples:
  - question: Weekly inflow by client
    sql: SELECT ...
```

**saved_queries.yaml**: the most-asked questions as verified, parameterized SQL.
```yaml
- name: weekly_inflow_by_client
  description: Appointments created per client per week (Monday start); excludes backfill and the current partial week.
  params:
    weeks: {type: int, default: 4, min: 1, max: 26}
    client_name: {type: str, required: false}
  sql: |
    SELECT ...
```
- Parameters are passed via the connector's parameter binding, never string formatting.
- Validate parameter types and ranges with pydantic before execution.
- Every saved query must pass the SQL guard at server startup, or the server refuses to start.

Code behaviour: the allowlist is built from index.yaml. A drift check runs on startup against INFORMATION_SCHEMA (error if a documented table or column is missing; warn on undocumented ones). A bootstrap script generates skeleton table YAMLs (names and types) for me to fill in.

## 8. Tools
Docstrings are what Claude reads; write them precisely.
1. **list_saved_queries()**: names, descriptions, params. "Check this first: if a saved query answers the question, use it."
2. **run_saved_query(name, params, user_question)**: runs a saved query with validated params.
3. **list_tables()**: returns index.yaml content (rules, issues, table summaries).
4. **describe_table(table_name)**: returns that table's YAML plus live column types. Allowlisted tables only.
5. **run_query(sql, user_question, intent)**: guarded execution of Claude-written SQL.

All results: JSON with columns, rows, row_count, truncated flag, query_id. Hard cap of 100 rows. Rejections return a clear reason so Claude can fix the SQL and retry.

**Server instructions** (FastMCP `instructions`), kept short and stable:
1. Check saved queries first.
2. Otherwise call list_tables, then describe_table only for the tables you need.
3. Apply the global rules and known issues.
4. Aggregate in SQL.
5. State the date column, filters and exclusions used.
6. If the data can't answer, say so; never guess.

Note on prompt caching: in Claude's apps, caching is managed by Anthropic and isn't configurable. Our levers are small, stable context: keep tool descriptions and server instructions fixed (no timestamps or per-call variation), and load table details on demand.

## 9. Guardrails (`sql_guard.py`)
- Parse with sqlglot; reject unparseable SQL.
- Exactly one statement, of type SELECT/WITH/UNION. Reject everything else (DML, DDL, SHOW, DESCRIBE, CALL, COPY, PUT/GET, EXECUTE IMMEDIATE, SET, USE, GRANT…).
- Every referenced table must resolve to an allowlisted EV_PROD.GOLD table (unqualified names resolve to EV_PROD.GOLD; CTE names aren't tables).
- Configurable function denylist as an extra layer.
- Row cap: fetch 101 rows, return 100 with truncated=true.
- Session settings: STATEMENT_TIMEOUT_IN_SECONDS (default 60), QUERY_TAG = 'anka-mcp:<call_id>'.
- Tests must cover allowed queries, every blocked statement type, multi-statement injection (`SELECT 1; DROP TABLE x`), statements hidden in comments, non-allowlisted and cross-schema tables, CTE shadowing, denylisted functions, and every saved query.

## 10. Audit log (`audit.py`)
One JSONL line per tool call: timestamp, tool, user_question, intent, saved query name and params (if any), sql, status (ok/rejected/error), error, row_count, duration_ms, query_id. Local `logs/` for now (git-ignored); durable storage in Phase 6. The CEO will be told questions are logged.

## 11. Phases (stop after each for my review)
**Phase 0: Repo + Snowflake.** Project skeleton, pyproject, .gitignore (.env, *.p8, logs/), .env.example, README stub, sql/setup.sql (section 6). Done when: I've run setup.sql and connected as MCP_SVC_USER via MCP_READONLY_ROLE and MCP_WH.

**Phase 1: Snowflake client.** config.py, snowflake_client.py (key-pair auth, session settings, keep-alive, one automatic reconnect on token expiry), scripts/check_connection.py. Done when: the check prints user, role, warehouse.

**Phase 2: SQL guard.** sql_guard.py + full pytest suite. Done when: all tests pass and I can explain every rule.

**Phase 3: Catalog.** Pydantic models and loaders for index, table and saved-query YAMLs, the drift check, and the bootstrap script. Convert `docs/source/ev_query_guide.md` into index.yaml + FCT_APPOINTMENT.yaml + AGG_AUTOMATION_DAILY.yaml + DIM_CLIENT.yaml + saved_queries.yaml (its 8 verified queries, parameterized). Generate skeletons for the remaining tables for me to fill in. Done when: the catalog validates, drift check is clean, every saved query passes the guard.

**Phase 4: MCP server (stdio).** server.py with the five tools, server instructions, and audit logging; then a Dockerfile, run locally. Done when: everything works in MCP Inspector, directly and in Docker.

**Phase 5: Replace the MVP.** Swap Snowflake-Labs for this server in Claude Desktop; update the Project (remove the static guide). Re-run the MVP's test questions: weekly inflow by client; automation share by client this month; go-live RAG (must say data unavailable); SLA trend; top payers with automation (blank payer shown as Unmapped); the Nov 9 drop (day off). Compare accuracy and cost with the MVP. Done when: all pass and cost per question is equal or lower.

**Phase 6: Azure + handover.** Design doc first (no code): streamable HTTP transport, Azure Container Apps (scale-to-zero vs always-on), Azure Container Registry, Key Vault for the key, OAuth via Microsoft Entra ID for the Claude custom connector, Snowflake network policy and static egress IP (NAT gateway cost), durable audit log storage, monthly cost estimate. Implement after I approve, then onboard the CEO.

**After launch:** review the audit log regularly; turn repeated questions into saved queries; fix catalog gaps behind wrong answers; add silver tables when needed (deterministically encrypted columns flagged, usable for COUNT DISTINCT and joins only).

## 12. Open items (raise at the relevant phase)
- Monthly credit quota for MCP_WH (Phase 0)
- Whether to expose GOLD directly or via views in EV_PROD.ANALYTICS, which already exists (Phase 0)
- [confirm] items carried over from the query guide: backlog definition, backfill handling for completed-date trends, visit-type grouping (Phase 3)
- Whether Anka uses Microsoft Entra ID for logins; whether the CEO's Claude plan supports custom connectors (Phase 6)
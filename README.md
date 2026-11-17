# ev_analytics_mcp

Custom MCP server (Python) that lets Claude answer business questions about EV operations
from Snowflake (`EV_PROD.GOLD`). Claude writes SQL only when needed; the server supplies
business context, verified saved queries, and read-only query execution behind guardrails.

Status: Phase 0 (repo skeleton) in progress. See `CLAUDE.md` for the full plan and phases.

## Setup

```
uv sync
cp .env.example .env   # fill in Snowflake connection details
```
  

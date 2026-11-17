# EV Query Guide (for the AI assistant)

## Scope
- Data: EV_PROD.GOLD (Snowflake), production. Read-only, SELECT only.
- Normal appointment flow from 2026-09-18, updated daily; data runs through today, so the current week is partial.
- Join keys are IDs (CLIENT_ID, CAMPAIGN_ID, USER_ID, PAYER_PLAN_ID, APPOINTMENT_ID). Client names: join DIM_CLIENT.

## Which table to use
| Question about | Use |
|---|---|
| Automation share/status by client, campaign, payer, coverage, day | AGG_AUTOMATION_DAILY |
| Daily/weekly automation category mix per campaign | AGG_GOLIVE_DAILY / AGG_GOLIVE_WEEKLY |
| Inflow, completed volume, turnaround, SLA, escalations, backlog, visit types | FCT_APPOINTMENT |
| Every insurance plan on an appointment (any rank) | FCT_APPOINTMENT_COVERAGE |
| Status/assignee as of a past date | FCT_APPOINTMENT_STATUS_HISTORY |
| Staff productivity, downtime | FCT_USER_DAILY, FCT_DOWNTIME |

## Key tables
**FCT_APPOINTMENT**: one row per appointment, current state.
- CREATED_DATE: inflow date. SUBMITTED_DATE: completed date. Both UTC.
- INVENTORY_STATUS: Completed (SUBMITTED_DATE set) or Pending. Use for completed/backlog counts.
- STATUS_LABEL (current workflow state): Worked, Escalated, Ready For Allocation, Allocated, Truly Escalated, Cancelled, Reverified.
- AUTOMATION_STATUS_LABEL: Not Applicable, Partial, Full.
- AUTOMATION_CATEGORY: Manual (= Not Applicable), Partially automated (= Partial), Fully automated (= Full).
- SCOPE: Out of scope (= Not Applicable), In scope (= Partial + Full).
- AUTOMATED_FIELD_COUNT / TOTAL_FIELD_COUNT: fields filled by automation vs total. AUTOMATION_PCT is per row; never average it.
- IS_OVER_ESCALATION_SLA: true/false once submitted, null while pending. CREATED_TO_SUBMITTED_MIN: turnaround in minutes.
- COVERAGE_COMBO: Primary, Primary + Secondary, Primary + Secondary + Tertiary, No Insurance.
- PRIMARY_MASTER_PAYER_NAME: normalised primary payer; use for payer grouping.
- IMPORT_ID: null for backfill rows.

**AGG_AUTOMATION_DAILY**: one row per DATE (= created date) × client × campaign × primary master payer × coverage combo × automation status × scope. Measures: APPOINTMENT_COUNT, AUTOMATED_FIELDS, TOTAL_FIELDS. Has CLIENT_NAME, CAMPAIGN_NAME.

**AGG_GOLIVE_DAILY / WEEKLY**: one row per date (or WEEK_START, Monday) × client × campaign × AUTOMATION_CATEGORY, with APPOINTMENT_COUNT and CATEGORY_PCT.

**FCT_USER_DAILY**: one row per user × WORK_DATE × campaign. DAY_TYPE is Working or Holiday. Check that DAILY_TARGET is populated before reporting attainment.

## Business rules
- Percentages are ratios of summed counts: SUM(a)/NULLIF(SUM(b),0). Never average row-level percentages.
- Field automation % = SUM(AUTOMATED_FIELD_COUNT) / SUM(TOTAL_FIELD_COUNT).
- Weeks start Monday: DATE_TRUNC('week', date).
- Escalation = STATUS_LABEL IN ('Escalated', 'Truly Escalated').
- SLA breach rate = COUNT_IF(IS_OVER_ESCALATION_SLA) / COUNT(*) over submitted appointments.
- Backlog = INVENTORY_STATUS = 'Pending', excluding backfill. [confirm]

## Known data issues (check before answering)
1. **Backfill on 2026-09-18:** ~148k historical appointments loaded that day (IMPORT_ID null). Their CREATED_DATE is the load date, almost all are Not Applicable, and many are "Worked" with no SUBMITTED_DATE.
   - Exclude them from EVERY rate, share, trend, turnaround, SLA and backlog question; otherwise results are badly skewed.
   - FCT filter: NOT (CREATED_DATE = '2026-09-18' AND IMPORT_ID IS NULL).
   - AGG filter: DATE <> '2026-09-18' (also drops ~700 genuine rows from that day; mention if relevant).
   - Include them only when asked for all-time totals, and say so.
   - Completed-date trends: backfill SUBMITTED_DATEs go back to 2025-08-25 and appear to be real history; include and mention. [confirm]
2. **No go-live targets:** WEEKLY_TARGET, ATTAINMENT_PCT and RAG in AGG_GOLIVE_WEEKLY are null. Target and red/amber/green questions can't be answered; say so.
3. **Unmapped payers:** ~17k appointments have a blank PRIMARY_MASTER_PAYER_NAME. Show them as "Unmapped".
4. **Bad visit dates:** VISIT_DATE ranges from year 0101 to 6111. Prefer CREATED_DATE; if VISIT_DATE is needed, filter to plausible dates and say so.
5. **Messy visit types:** 894 raw values, ~18.7k blank, many doctor-specific. Keep raw unless asked to group; then group by the code before " : ", treat blank as Unknown, and state that. [confirm]
6. **Partial periods, weekends and days off:** the current week/month is partial, weekends have little or no volume, and company days off have near-zero completions (known: 2026-11-09). Before calling a day's volume a drop, check FCT_USER_DAILY for DAY_TYPE = 'Holiday' on that date. Compare full weeks or working days, and say so.

## Example queries (verified on EV_PROD)
```sql
-- 1. Automation status share by client and month
SELECT CLIENT_NAME, DATE_TRUNC('month', DATE) AS month, SUM(APPOINTMENT_COUNT) AS appointments,
       SUM(IFF(AUTOMATION_STATUS_LABEL = 'Full', APPOINTMENT_COUNT, 0)) / NULLIF(SUM(APPOINTMENT_COUNT), 0) AS full_share,
       SUM(IFF(AUTOMATION_STATUS_LABEL = 'Partial', APPOINTMENT_COUNT, 0)) / NULLIF(SUM(APPOINTMENT_COUNT), 0) AS partial_share
FROM EV_PROD.GOLD.AGG_AUTOMATION_DAILY
WHERE DATE <> '2026-09-18'
GROUP BY 1, 2 ORDER BY 1, 2;

-- 2. Weekly inflow by client
SELECT DATE_TRUNC('week', f.CREATED_DATE) AS week_start, c.CLIENT_NAME, COUNT(*) AS appointments
FROM EV_PROD.GOLD.FCT_APPOINTMENT f JOIN EV_PROD.GOLD.DIM_CLIENT c ON c.CLIENT_ID = f.CLIENT_ID
WHERE NOT (f.CREATED_DATE = '2026-09-18' AND f.IMPORT_ID IS NULL)
GROUP BY 1, 2 ORDER BY 1, 2;

-- 3. Field automation % for in-scope appointments, by month
SELECT DATE_TRUNC('month', CREATED_DATE) AS month,
       SUM(AUTOMATED_FIELD_COUNT) / NULLIF(SUM(TOTAL_FIELD_COUNT), 0) AS field_automation_pct
FROM EV_PROD.GOLD.FCT_APPOINTMENT
WHERE SCOPE = 'In scope' AND NOT (CREATED_DATE = '2026-09-18' AND IMPORT_ID IS NULL)
GROUP BY 1 ORDER BY 1;

-- 4. Daily completed volume, last 30 days
SELECT SUBMITTED_DATE, COUNT(*) AS completed
FROM EV_PROD.GOLD.FCT_APPOINTMENT
WHERE SUBMITTED_DATE >= DATEADD(day, -30, CURRENT_DATE())
GROUP BY 1 ORDER BY 1;

-- 5. SLA breach rate and median turnaround by client and week
SELECT c.CLIENT_NAME, DATE_TRUNC('week', f.SUBMITTED_DATE) AS week_start, COUNT(*) AS submitted,
       COUNT_IF(f.IS_OVER_ESCALATION_SLA) / COUNT(*) AS sla_breach_rate,
       MEDIAN(f.CREATED_TO_SUBMITTED_MIN) AS median_turnaround_min
FROM EV_PROD.GOLD.FCT_APPOINTMENT f JOIN EV_PROD.GOLD.DIM_CLIENT c ON c.CLIENT_ID = f.CLIENT_ID
WHERE f.SUBMITTED_DATE IS NOT NULL AND NOT (f.CREATED_DATE = '2026-09-18' AND f.IMPORT_ID IS NULL)
GROUP BY 1, 2 ORDER BY 1, 2;

-- 6. Escalation rate by client and month
SELECT c.CLIENT_NAME, DATE_TRUNC('month', f.CREATED_DATE) AS month,
       COUNT_IF(f.STATUS_LABEL IN ('Escalated', 'Truly Escalated')) / COUNT(*) AS escalation_rate
FROM EV_PROD.GOLD.FCT_APPOINTMENT f JOIN EV_PROD.GOLD.DIM_CLIENT c ON c.CLIENT_ID = f.CLIENT_ID
WHERE NOT (f.CREATED_DATE = '2026-09-18' AND f.IMPORT_ID IS NULL)
GROUP BY 1, 2 ORDER BY 1, 2;

-- 7. Current backlog by client and workflow status
SELECT c.CLIENT_NAME, f.STATUS_LABEL, COUNT(*) AS pending
FROM EV_PROD.GOLD.FCT_APPOINTMENT f JOIN EV_PROD.GOLD.DIM_CLIENT c ON c.CLIENT_ID = f.CLIENT_ID
WHERE f.INVENTORY_STATUS = 'Pending' AND NOT (f.CREATED_DATE = '2026-09-18' AND f.IMPORT_ID IS NULL)
GROUP BY 1, 2 ORDER BY 1, 3 DESC;

-- 8. Top 10 primary payers by volume, with in-scope share
SELECT COALESCE(NULLIF(PRIMARY_MASTER_PAYER_NAME, ''), 'Unmapped') AS payer, SUM(APPOINTMENT_COUNT) AS appointments,
       SUM(IFF(SCOPE = 'In scope', APPOINTMENT_COUNT, 0)) / NULLIF(SUM(APPOINTMENT_COUNT), 0) AS in_scope_share
FROM EV_PROD.GOLD.AGG_AUTOMATION_DAILY
WHERE DATE <> '2026-09-18'
GROUP BY 1 ORDER BY 2 DESC LIMIT 10;
```

## Answer rules
- Aggregate in SQL. Never return more than 100 rows.
- State the date column and filters used, and whether backfill rows were excluded.
- If a known data issue affects the answer, say so in one line.
- If the data can't answer it (e.g. targets/RAG), say so plainly. Never estimate or guess.
- Show SQL when asked.

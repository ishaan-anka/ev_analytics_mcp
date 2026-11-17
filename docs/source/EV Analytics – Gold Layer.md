# EV Analytics – Gold Layer

Oct 28, 2026 · @Ishaan

Gold (`GOLD`) is the reporting layer of the EV analytics platform on Snowflake: **7 dimensions, 5 fact tables and 3 aggregates**. Power BI reads only from it. It covers every visual on the three EV dashboard pages except Cost Breakdown and the duplicate count in Chart Inventory, which need connector and import data that is not ingested today.

&#91;embedded content: EV medallion flow · Postgres to Power BI\]

Gold is built from silver, the cleaned and deduplicated copy of the EV Postgres data. It refreshes automatically after each daily load and carries no patient PHI, only IDs and derived attributes such as age band and gender.

## Gold model

Gold is a star schema with one fact per business process. Appointment work has 3 facts and serves all three dashboard pages today. Workforce has 2 facts, for productivity reporting. Each dimension is flattened one level, and IDs are the keys.

**Dimensions**

| Dimension | Grain | Built from | Columns |
| --- | --- | --- | --- |
| `DIM_DATE` | day | generated | date key, week start, ISO week, week of month, month, is\_weekend |
| `DIM_CLIENT` | client | `CLIENTS` | name, code, NPI, time zone, escalation timeout days |
| `DIM_CAMPAIGN` | campaign | `CAMPAIGNS` + `CLIENTS` + `EHRS` | campaign, client and EHR names; escalation SLA; auto-allocation |
| `DIM_PROVIDER` | provider | `PROVIDERS` + client + address | full name, NPI, taxonomy, city / state |
| `DIM_FACILITY` | facility | `FACILITIES` + client + address | name, city / state |
| `DIM_PAYER_PLAN` | payer plan | payer plan + payer + masters | plan, plan type and category, payer, payer type, automation provider and enabled flag, master payer, match score |
| `DIM_USER` | user | `USERS` + OJT | emp\_id, name, app role, experience type, joined date, tenure, active |

**Facts**

| Fact | Grain | Process | Main measures |
| --- | --- | --- | --- |
| `FCT_APPOINTMENT` | appointment, current state | appointment work | campaign name, status label, automation status label, scope, automation category, field counts, automation %, payers by rank, coverage combo, turnaround, SLA flag, inventory status |
| `FCT_APPOINTMENT_COVERAGE` | appointment × coverage rank | appointment work | one row per plan an appointment carries (rank, plan name, payer, automation status); counts a payer whatever its rank |
| `FCT_APPOINTMENT_STATUS_HISTORY` | appointment version (valid from / to) | appointment work | status and automation status as of any past date; transitions; assigned user at the time |
| `FCT_DOWNTIME` | downtime line (user × shift date × category) | workforce | minutes, half day, kind, approval state and level, system-down flag |
| `FCT_USER_DAILY` | user × work date × campaign | workforce | day type, appointments worked and submitted, target, productive minutes, downtime minutes, attainment % |

**Aggregates**, for fast dashboard pages:

| Aggregate | Grain | Serves |
| --- | --- | --- |
| `AGG_AUTOMATION_DAILY` | date × client × campaign × primary payer × coverage combo × automation status × scope | Automation Status page |
| `AGG_GOLIVE_DAILY` | date × client × campaign × automation category | Production Go-Live (Daily) |
| `AGG_GOLIVE_WEEKLY` | week × client × campaign × automation category | Production Go-Live (Weekly): target, FTE requirement, attainment and RAG colour per category |

Definitions match the current report (95,685 total = 39,744 in scope + 55,941 out of scope):

- **One label column per status, not one true/false flag per status.** An appointment holds a single `AUTOMATION_STATUS_LABEL`, `SCOPE` and `AUTOMATION_CATEGORY`, so it can never be in two statuses at once, even after a faulty pipeline run. Which scope and category each status belongs to is set once per status in the code reference table (`REF_ENUM`), not in pipeline logic.
- **Scope:** In scope for every automation status except "Not Eligible for AI", which is Out of scope.
- **Automation category:** Complete Automation → Fully automated, Partial Automation → Partially automated, every other status → Manual. Total = Fully + Partially + Manual.
- **Aggregates hold one row per status or category,** so totals are sums of rows and a new status needs no new column.
- **Work dates:** in UTC; inflow date = created date, worked date = submitted date.

## Open questions that affect gold

- [ ] Cost Breakdown and Chart Inventory duplicates: bring back `connector_runs` (plus a rate card) and `import_logs`, or drop those visuals? Pending leadership.
- [ ] Status and automation labels: code meanings from the EV app enums, needed for every flag and label column.
- [ ] Inflow type (Regular / Add-on) and note-posting outcome: which `custom_data` keys hold them.
- [ ] Go-Live weekly targets (450 / 150 / 75) and FTE productivity: where they come from.
- [ ] Work-date time zone: IST (assumed), client-local or UTC?
- [ ] Downtime approval: which state code means approved.
- [ ] Productivity target: which `target_settings.metric_code` drives `FCT_USER_DAILY`.

## Appendix A: Gold dimensions

Types are Snowflake types. IDs are `NUMBER(38,0)` and text is `VARCHAR`. "Label" means the code's text, taken from the app's enum list. This is the planned design, so a type may shift slightly when the SQL is written.

**`DIM_DATE`**: one row per calendar day, from the earliest to the latest date found in the data, with new dates added as they appear, so no row drops out of a date join.

| Column | Type | Derivation |
| --- | --- | --- |
| `DATE_KEY` | NUMBER(8,0) | date as YYYYMMDD |
| `DATE` | DATE | generated |
| `YEAR` / `QUARTER` / `MONTH` | NUMBER | from `DATE` |
| `MONTH_NAME` | VARCHAR | `MONTHNAME(DATE)` |
| `YEAR_MONTH` | VARCHAR | `YYYY-MM` |
| `WEEK_START` | DATE | Monday of the week (`DATE_TRUNC('week', DATE)`) |
| `ISO_WEEK` | NUMBER | `WEEKISO(DATE)` |
| `WEEK_OF_MONTH` | NUMBER | `CEIL(DAY(DATE) / 7)`; the dashboard's "Week of Month" slicer |
| `DAY_NAME` | VARCHAR | `DAYNAME(DATE)` |
| `IS_WEEKEND` | BOOLEAN | Saturday or Sunday |

**`DIM_CLIENT`**: one row per client.

| Column | Type | Derivation |
| --- | --- | --- |
| `CLIENT_ID` | NUMBER(38,0) | `CLIENTS.ID` |
| `CLIENT_NAME` | VARCHAR | `CLIENTS.NAME` |
| `CLIENT_CODE` | VARCHAR | `CLIENTS.CLIENT_CODE` |
| `LEGAL_NAME` | VARCHAR | `CLIENTS.LEGAL_NAME` |
| `CLIENT_NPI` | VARCHAR | `CLIENTS.NPI` |
| `TIME_ZONE_ID` | VARCHAR | `CLIENTS.TIME_ZONE_ID` |
| `CLIENT_ESCALATION_TIMEOUT_DAYS` | NUMBER | `CLIENTS.CLIENT_ESCALATION_TIMEOUT_DAYS` |
| `CLIENT_STATUS_LABEL` | VARCHAR | label of `CLIENTS.STATUS` |

**`DIM_CAMPAIGN`**: one row per campaign.

| Column | Type | Derivation |
| --- | --- | --- |
| `CAMPAIGN_ID` | NUMBER(38,0) | `CAMPAIGNS.ID` |
| `CAMPAIGN_NAME` | VARCHAR | `CAMPAIGNS.NAME` |
| `CLIENT_ID` / `CLIENT_NAME` | NUMBER / VARCHAR | `CAMPAIGNS.CLIENT_ID` → `CLIENTS.NAME` |
| `EHR_ID` / `EHR_NAME` | NUMBER / VARCHAR | `CAMPAIGNS.EHR_ID` → `EHRS.NAME` |
| `ESCALATION_SLA_SECONDS` | NUMBER | `CAMPAIGNS.ESCALATION_SLA_SECONDS` |
| `AUTO_ALLOCATION_ENABLED` | BOOLEAN | `CAMPAIGNS.AUTO_ALLOCATION_ENABLED` |
| `CAMPAIGN_STATUS_LABEL` | VARCHAR | label of `CAMPAIGNS.STATUS` |
| `CAMPAIGN_CREATED_AT_UTC` | TIMESTAMP\_NTZ | `CAMPAIGNS.CREATED_DATE_TIME_UTC` |

**`DIM_PROVIDER`**: one row per provider.

| Column | Type | Derivation |
| --- | --- | --- |
| `PROVIDER_ID` | NUMBER(38,0) | `PROVIDERS.ID` |
| `PROVIDER_NAME` | VARCHAR | first + middle + last name, joined with spaces |
| `PROVIDER_NPI` | VARCHAR | `PROVIDERS.NPI` |
| `TAXONOMY_CODE` | VARCHAR | `PROVIDERS.TAXONOMY_CODE` |
| `CLIENT_ID` / `CLIENT_NAME` | NUMBER / VARCHAR | `PROVIDERS.CLIENT_ID` → `CLIENTS.NAME` |
| `PROVIDER_CITY` / `PROVIDER_STATE` | VARCHAR | the provider's primary address |

**`DIM_FACILITY`**: one row per facility.

| Column | Type | Derivation |
| --- | --- | --- |
| `FACILITY_ID` | NUMBER(38,0) | `FACILITIES.ID` |
| `FACILITY_NAME` | VARCHAR | `FACILITIES.NAME` |
| `CLIENT_ID` / `CLIENT_NAME` | NUMBER / VARCHAR | `FACILITIES.CLIENT_ID` → `CLIENTS.NAME` |
| `FACILITY_CITY` / `FACILITY_STATE` / `FACILITY_POSTAL_CODE` | VARCHAR | the facility's primary address |

**`DIM_PAYER_PLAN`**: one row per payer plan.

| Column | Type | Derivation |
| --- | --- | --- |
| `PAYER_PLAN_ID` | NUMBER(38,0) | `PAYER_PLANS.ID` |
| `PLAN_NAME` / `PLAN_TYPE` / `PLAN_CATEGORY` | VARCHAR | `PAYER_PLANS` |
| `PAYER_ID` / `PAYER_NAME` / `PAYER_TYPE` | NUMBER / VARCHAR | `PAYER_PLANS.PAYER_ID` → `PAYERS` |
| `AUTOMATION_PROVIDER` | VARCHAR | `PAYERS.AUTOMATION_PROVIDER` |
| `AUTOMATION_ENABLED` | BOOLEAN | `PAYERS.AUTOMATION_ENABLED` |
| `MASTER_PLAN_NAME` | VARCHAR | `PAYER_PLANS.PAYER_PLAN_MASTER_ID` → `PAYER_PLAN_MASTERS.PLAN_NAME` |
| `PAYER_MASTER_ID` / `MASTER_PAYER_NAME` | NUMBER / VARCHAR | the plan master's payer master if set, else the payer's `PAYER_MASTER_ID`, → `PAYER_MASTERS.NAME` |
| `MATCH_SCORE` | NUMBER(5,2) | `PAYER_PLANS.MATCH_SCORE` (confidence of the master mapping) |
| `PAYER_PLAN_MASTER_SOURCE` | VARCHAR | `PAYER_PLANS.PAYER_PLAN_MASTER_SOURCE` |

**`DIM_USER`**: one row per user.

| Column | Type | Derivation |
| --- | --- | --- |
| `USER_ID` | NUMBER(38,0) | `USERS.ID` |
| `EMP_ID` | VARCHAR | `USERS.EMP_ID` |
| `USER_NAME` | VARCHAR | first + last name |
| `APP_ROLE` | VARCHAR | `USERS.ROLE` |
| `EXPERIENCE_TYPE` | VARCHAR | label of `USERS.EXPERIENCE_TYPE` |
| `JOINED_DATE` | DATE | `USERS.JOINED_DATE` |
| `TENURE_MONTHS` | NUMBER | months from `JOINED_DATE` to today |
| `OJT_START_DATE` | DATE | latest `OJT_RECORDS.START_DATE` for the user |
| `OJT_LADDER_TYPE` | VARCHAR | label of `OJT_RECORDS.LADDER_TYPE` |
| `IS_ACTIVE` | BOOLEAN | `USERS.DEACTIVATED_AT_UTC IS NULL` |

## Appendix B: Gold facts

Work dates are in UTC: `TO_DATE(<utc timestamp>)`. Each `*_DATE_KEY` is that date as YYYYMMDD. Flags compare against the labels the current report uses.

**`FCT_APPOINTMENT`**: one row per appointment, in its current state. Source: appointments, joined to campaign, coverage, payer and patient.

| Column | Type | Derivation |
| --- | --- | --- |
| `APPOINTMENT_ID` | NUMBER(38,0) | `APPOINTMENTS.ID` |
| `CAMPAIGN_ID`, `PROVIDER_ID`, `FACILITY_ID`, `PATIENT_ID`, `ASSIGNED_USER_ID`, `IMPORT_ID` | NUMBER(38,0) | same columns on `APPOINTMENTS` |
| `CAMPAIGN_NAME` | VARCHAR | `CAMPAIGNS.NAME` via `CAMPAIGN_ID` |
| `CLIENT_ID` | NUMBER(38,0) | `CAMPAIGNS.CLIENT_ID` via `CAMPAIGN_ID` |
| `VISIT_DATE` / `VISIT_DATE_KEY` | DATE / NUMBER(8,0) | `APPOINTMENTS.VISIT_DATE` |
| `VISIT_TYPE` | VARCHAR | `APPOINTMENTS.VISIT_TYPE` |
| `CREATED_AT_UTC` / `SUBMITTED_AT_UTC` | TIMESTAMP\_NTZ | `CREATED_DATE_TIME_UTC` / `SUBMITTED_DATE_TIME_UTC` |
| `CREATED_DATE` / `CREATED_DATE_KEY` | DATE / NUMBER(8,0) | UTC date of `CREATED_AT_UTC` (inflow date) |
| `SUBMITTED_DATE` / `SUBMITTED_DATE_KEY` | DATE / NUMBER(8,0) | UTC date of `SUBMITTED_AT_UTC` (worked date) |
| `STATUS_LABEL` | VARCHAR | label of `APPOINTMENTS.STATUS` (e.g. Good to be Seen, Escalation, Appointment Cancelled, Forwarded to Client) |
| `INVENTORY_STATUS` | VARCHAR | `Completed` if `SUBMITTED_AT_UTC` is set, else `Pending`. Imported = row count |
| `AUTOMATION_STATUS_LABEL` | VARCHAR | label of `APPOINTMENTS.AUTOMATION_STATUS` (Complete Automation, Partial Automation, Skipped, Not Eligible for AI, …) |
| `SCOPE` | VARCHAR | In scope / Out of scope, looked up for the automation status in `REF_ENUM` |
| `AUTOMATION_CATEGORY` | VARCHAR | Fully automated / Partially automated / Manual, looked up for the automation status in `REF_ENUM` |
| `AUTOMATED_FIELD_COUNT` / `TOTAL_FIELD_COUNT` | NUMBER | `APPOINTMENTS` columns of the same name |
| `AUTOMATION_PCT` | NUMBER(5,2) | `APPOINTMENTS.AUTOMATION_PCT` (per appointment) |
| `PRIMARY_` / `SECONDARY_` / `TERTIARY_PAYER_PLAN_ID` | NUMBER(38,0) | 1st / 2nd / 3rd coverage plan by `COVERAGE_RANK` for the appointment's patient coverage |
| `PRIMARY_PAYER_NAME`, `PRIMARY_MASTER_PAYER_NAME`, `PRIMARY_PLAN_TYPE` | VARCHAR | primary plan → `DIM_PAYER_PLAN` |
| `SECONDARY_PAYER_NAME` / `TERTIARY_PAYER_NAME` | VARCHAR | secondary / tertiary plan → `DIM_PAYER_PLAN` |
| `COVERAGE_COUNT` | NUMBER | number of coverage plans (0 if none) |
| `COVERAGE_COMBO` | VARCHAR | 0 → No Insurance, 1 → Primary, 2 → Primary + Secondary, 3+ → Primary + Secondary + Tertiary |
| `CREATED_TO_SUBMITTED_MIN` | NUMBER | `DATEDIFF(minute, CREATED_AT_UTC, SUBMITTED_AT_UTC)` |
| `ESCALATION_SLA_SECONDS` | NUMBER | `CAMPAIGNS.ESCALATION_SLA_SECONDS` |
| `IS_OVER_ESCALATION_SLA` | BOOLEAN | created → submitted seconds > SLA (null if not submitted) |
| `INFLOW_TYPE` | VARCHAR | Regular / Add-on, from `custom_data` (key to be confirmed) |
| `NOTE_POSTING_STATUS` | VARCHAR | auto closed / manual review / manual work (source to be confirmed) |
| `PATIENT_GENDER` | VARCHAR | `PATIENTS.GENDER` |
| `PATIENT_AGE_BAND` | VARCHAR | age at `VISIT_DATE` from DOB or birth year: 0–17, 18–64, 65+, Unknown |

**`FCT_APPOINTMENT_COVERAGE`**: one row per appointment × coverage plan.

| Column | Type | Derivation |
| --- | --- | --- |
| `APPOINTMENT_ID` | NUMBER(38,0) | `APPOINTMENTS.ID` |
| `COVERAGE_ORDER` | NUMBER | 1, 2, 3… by `COVERAGE_RANK` |
| `COVERAGE_ROLE` | VARCHAR | 1 → Primary, 2 → Secondary, 3 → Tertiary |
| `PAYER_PLAN_ID` | NUMBER(38,0) | `COVERAGE_PLANS.PAYER_PLAN_ID` |
| `PLAN_NAME` / `PLAN_TYPE` | VARCHAR | → `DIM_PAYER_PLAN` |
| `PAYER_NAME` / `MASTER_PAYER_NAME` | VARCHAR | → `DIM_PAYER_PLAN` |
| `EFFECTIVE_FROM` / `EFFECTIVE_TO` | DATE | `COVERAGE_PLANS` |
| `CAMPAIGN_ID`, `CLIENT_ID`, `CREATED_DATE_KEY` | NUMBER | copied from `FCT_APPOINTMENT` |
| `AUTOMATION_STATUS_LABEL` | VARCHAR | copied from `FCT_APPOINTMENT` |

**`FCT_APPOINTMENT_STATUS_HISTORY`**: one row per captured appointment version.

| Column | Type | Derivation |
| --- | --- | --- |
| `APPOINTMENT_ID` | NUMBER(38,0) | appointment ID |
| `VALID_FROM_UTC` | TIMESTAMP\_NTZ | that version's `UPDATED_DATE_TIME_UTC` |
| `VALID_TO_UTC` | TIMESTAMP\_NTZ | the next version's `UPDATED_DATE_TIME_UTC` (null = current) |
| `IS_CURRENT` | BOOLEAN | `VALID_TO_UTC IS NULL` |
| `STATUS_LABEL` / `AUTOMATION_STATUS_LABEL` | VARCHAR | labels of that version's codes |
| `AUTOMATION_PCT` | NUMBER(5,2) | that version's value |
| `ASSIGNED_USER_ID` | NUMBER(38,0) | who was assigned in that version |

**`FCT_DOWNTIME`**: one row per downtime line.

| Column | Type | Derivation |
| --- | --- | --- |
| `DOWNTIME_LINE_ID` | NUMBER(38,0) | `DOWNTIME_LINES.ID` |
| `USER_ID`, `CAMPAIGN_ID`, `CATEGORY_ID` | NUMBER(38,0) | `DOWNTIME_LINES` |
| `SHIFT_DATE` / `SHIFT_DATE_KEY` | DATE / NUMBER(8,0) | `DOWNTIME_LINES.SHIFT_DATE` |
| `CATEGORY_NAME` | VARCHAR | `DOWNTIME_CATEGORIES.NAME` |
| `IS_SYSTEM_DOWN` | BOOLEAN | `DOWNTIME_CATEGORIES.SYSTEM_DOWN` |
| `KIND_LABEL` / `STATE_LABEL` / `LEVEL_LABEL` | VARCHAR | labels of `KIND`, `STATE`, `LEVEL` |
| `MINUTES` | NUMBER | `DOWNTIME_LINES.MINUTES` |
| `IS_HALF_DAY` | BOOLEAN | `DOWNTIME_LINES.HALF_DAY` |
| `IS_APPROVED` | BOOLEAN | `STATE_LABEL` = approved (code to be confirmed) |
| `DECIDED_BY_USER_ID` / `DECIDED_AT_UTC` | NUMBER / TIMESTAMP\_NTZ | `DOWNTIME_LINES` |

**`FCT_USER_DAILY`**: one row per user × work date × campaign.

| Column | Type | Derivation |
| --- | --- | --- |
| `USER_ID`, `CAMPAIGN_ID` | NUMBER(38,0) | users with a shift template or target split for the campaign |
| `WORK_DATE` / `DATE_KEY` | DATE / NUMBER(8,0) | every date from `DIM_DATE` |
| `DAY_TYPE` | VARCHAR | Holiday if the date is a campaign holiday (`HOLIDAYS`), else Week-off if the weekday is in `SHIFT_TEMPLATES.WEEK_OFFS`, else Working |
| `SHIFT_PRODUCTIVE_MINUTES` | NUMBER | `SHIFT_TEMPLATES.PRODUCTIVE_MINUTES` (the campaign's default template) when `DAY_TYPE` = Working, else 0 |
| `CAMPAIGN_MINUTES` | NUMBER | `TARGET_SPLIT_LINES.MINUTES` from the split in effect that day; otherwise `SHIFT_PRODUCTIVE_MINUTES` |
| `DOWNTIME_MINUTES` | NUMBER | `SUM(FCT_DOWNTIME.MINUTES)` for user, campaign, date where `IS_APPROVED` |
| `NET_PRODUCTIVE_MINUTES` | NUMBER | `GREATEST(CAMPAIGN_MINUTES − DOWNTIME_MINUTES, 0)` |
| `APPOINTMENTS_WORKED` | NUMBER | distinct appointments assigned to the user in a version captured that day |
| `APPOINTMENTS_SUBMITTED` | NUMBER | appointments with `SUBMITTED_DATE` = work date and assigned to the user at submission |
| `EXPERIENCE_TYPE` | VARCHAR | from `DIM_USER` |
| `RAMP_STEP` | NUMBER | working days since `OJT_START_DATE`, mapped to a step in `TARGET_SETTINGS.RAMP_STEPS`; null after ramp-up |
| `DAILY_TARGET` | NUMBER(10,2) | approved `TARGET_SETTINGS` row in effect for campaign + experience type: the ramp-step value if ramping, else `STEADY_TARGET`, × `NET_PRODUCTIVE_MINUTES / SHIFT_PRODUCTIVE_MINUTES` |
| `ATTAINMENT_PCT` | NUMBER(6,2) | `100 × APPOINTMENTS_SUBMITTED / DAILY_TARGET` (null if target is 0) |

## Appendix C: Gold aggregates

Every aggregate is a `GROUP BY` over `FCT_APPOINTMENT`, with the status or category as one of the grouping columns. Each row holds one status, so there is no column per status:

- A total is the sum of the rows, so nothing can be counted twice.
- A new status appears as new rows with no schema change.
- Power BI pivots the rows into columns where a visual needs them.

Percentages are a ratio of summed counts, never an average of per-row percentages, so they stay correct at any roll-up level.

**`AGG_AUTOMATION_DAILY`**: one row per date × client × campaign × primary master payer × coverage combo × automation status × scope.

| Column | Type | Derivation |
| --- | --- | --- |
| `DATE` / `DATE_KEY` | DATE / NUMBER(8,0) | `CREATED_DATE` / `CREATED_DATE_KEY` (group key) |
| `CLIENT_ID` / `CLIENT_NAME` | NUMBER / VARCHAR | group key; name from `DIM_CLIENT` |
| `CAMPAIGN_ID` / `CAMPAIGN_NAME` | NUMBER / VARCHAR | group key; name from `FCT_APPOINTMENT` |
| `PRIMARY_MASTER_PAYER_NAME`, `PRIMARY_PAYER_TYPE`, `COVERAGE_COMBO` | VARCHAR | group keys |
| `AUTOMATION_STATUS_LABEL` | VARCHAR | group key |
| `SCOPE` | VARCHAR | group key (In scope / Out of scope) |
| `APPOINTMENT_COUNT` | NUMBER | `COUNT(*)` |
| `AUTOMATED_FIELDS` / `TOTAL_FIELDS` | NUMBER | `SUM(AUTOMATED_FIELD_COUNT)` / `SUM(TOTAL_FIELD_COUNT)` |
| In Power BI: in-scope % | measure | `SUM(APPOINTMENT_COUNT)` where `SCOPE` = In scope ÷ `SUM(APPOINTMENT_COUNT)` (report: 39,744 / 95,685 = 41.5%) |
| In Power BI: status share % | measure | `SUM(APPOINTMENT_COUNT)` for one status ÷ the total (report: 659 / 4,021 = 16.39% complete) |
| In Power BI: field automation % | measure | `SUM(AUTOMATED_FIELDS) / SUM(TOTAL_FIELDS)` |

**`AGG_GOLIVE_DAILY`**: one row per date × client × campaign × automation category (Production Go-Live, daily).

| Column | Type | Derivation |
| --- | --- | --- |
| `DATE` | DATE | `CREATED_DATE` (group key) |
| `WEEK_START` | DATE | `DATE_TRUNC('week', DATE)` |
| `CLIENT_ID` / `CLIENT_NAME`, `CAMPAIGN_ID` / `CAMPAIGN_NAME` | NUMBER / VARCHAR | group keys and names |
| `AUTOMATION_CATEGORY` | VARCHAR | group key: Fully automated / Partially automated / Manual |
| `APPOINTMENT_COUNT` | NUMBER | `COUNT(*)` |
| `CATEGORY_PCT` | NUMBER(6,4) | `APPOINTMENT_COUNT` ÷ the day's total for the campaign (`SUM(APPOINTMENT_COUNT) OVER (PARTITION BY DATE, CAMPAIGN_ID)`). Report: the three rows 44 + 41 + 237 = 322, so Fully = 13.66% |

**`AGG_GOLIVE_WEEKLY`**: one row per week × client × campaign × automation category (Production Go-Live, weekly).

| Column | Type | Derivation |
| --- | --- | --- |
| `WEEK_START`, `CLIENT_ID` / `CLIENT_NAME`, `CAMPAIGN_ID` / `CAMPAIGN_NAME`, `AUTOMATION_CATEGORY` | DATE / NUMBER / VARCHAR | group keys and names |
| `APPOINTMENT_COUNT` | NUMBER | `SUM` of the daily rows |
| `CATEGORY_PCT` | NUMBER(6,4) | weekly count ÷ the week's total for the campaign (re-computed, not averaged) |
| `WEEKLY_TARGET` | NUMBER | target for this campaign and category in effect at `WEEK_START`, one row per category (e.g. 450 / 150 / 75; source to be confirmed) |
| `ITEMS_PER_FTE_WK` | NUMBER | weekly throughput of one FTE for this category, from the same target row |
| `FTE_REQUIRED` | NUMBER(10,2) | `APPOINTMENT_COUNT / ITEMS_PER_FTE_WK`; total FTE = sum of the category rows |
| `ATTAINMENT_PCT` | NUMBER(6,2) | `100 × APPOINTMENT_COUNT / WEEKLY_TARGET` |
| `RAG` | VARCHAR | Green if attainment ≥ `REPORT_SETTINGS.GREEN_FROM_PCT`, Amber if ≥ `AMBER_FROM_PCT`, else Red; null if no target |

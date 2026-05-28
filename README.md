# AI Biller Agent

Automated billing agent that replicates the manual billing workflow: fetch unbilled services → group by insurer → create invoice batches → check scrubbing errors → submit for human review.

Built with [Strands Agents SDK](https://github.com/strands-agents/sdk-python) on AWS Bedrock, designed to deploy on AWS Bedrock AgentCore.

---

## How It Works

The agent runs a **supervisor + 3 subagents** pattern:

```
Supervisor (Nova Pro)
├── unbilled_subagent   → fetches unbilled service lines for a date range
├── batcher_subagent    → groups lines by insurer, creates one draft batch each
└── scrubber_subagent   → checks each batch for scrubbing errors
```

After all three subagents complete, the supervisor calls `submit_for_review` to flag the run for a human billing specialist. **The agent never posts or sends claims** — that step always requires human approval.

Every tool call is audit-logged to `AI.tblAgentAction` via the `.NET AgentApi`. Each run is tracked in `AI.tblAgentRun`.

### Run Lifecycle

```
POST /agent/runs          → open run, get runId
  unbilled_subagent       → GET  /tools/billing/unbilled-services
  batcher_subagent        → POST /tools/billing/create-invoices  (once per insurer)
  scrubber_subagent       → GET  /tools/billing/batches/{id}/scrubbing-errors
  submit_for_review       → POST /agent/human-review
PATCH /agent/runs/{id}    → close run with status NeedsReview
```

### Severity Logic

| Condition | Severity |
|---|---|
| Result set truncated OR any batch failed | `high` |
| Scrubbing errors OR ungroupable lines | `medium` |
| Clean run | `low` |

---

## Prerequisites

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) package manager
- AWS CLI logged in (`aws sso login` or `aws configure`)
- AWS account with Bedrock access (model: `apac.amazon.nova-pro-v1:0`)
- The .NET `Calmanac.AgentApi` running locally or on a server

---

## Setup

```bash
cd biller-agent
uv sync
```

---

## Running Locally

### Step 1 — Start the .NET AgentApi

```bash
# In the PMSContractsAndCredentialing/ repo
PATH="$HOME/.dotnet:$PATH" dotnet run --project Calmanac.AgentApi --urls http://localhost:5050
```

Verify it's up:
```bash
curl http://localhost:5050/health
```

### Step 2 — Start the biller-agent server

```bash
AGENTAPI_BASE_URL=http://localhost:5050 \
AGENTAPI_COMPANY_ID=10 \
AGENTAPI_USER_ID=3172 \
AGENTAPI_AGENT_CODE=BILLING \
AWS_REGION=ap-south-1 \
uv run python agent_runtime.py
```

The agent listens on `http://127.0.0.1:8080`.

### Step 3 — Trigger a billing run

```bash
curl -X POST http://127.0.0.1:8080/invocations \
  -H "Content-Type: application/json" \
  -d '{"companyId": 10, "startDate": "2026-01-01", "endDate": "2026-05-25"}'
```

Expected response:
```json
{
  "runId": 18,
  "status": "NeedsReview",
  "summary": "Created 13 draft batch(es); 0 insurer group(s) failed; 0 scrubbing error(s); 0 ungroupable line(s). Batch IDs: [...]."
}
```

---

## Environment Variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `AGENTAPI_BASE_URL` | Yes | — | Base URL of the .NET AgentApi |
| `AGENTAPI_COMPANY_ID` | Yes | — | Company ID for the billing run |
| `AGENTAPI_USER_ID` | Yes | — | User ID to attribute the run to |
| `AGENTAPI_AGENT_CODE` | No | `BILLING` | Agent registry code in the DB |
| `BILLER_MODEL_ID` | No | `apac.amazon.nova-pro-v1:0` | Bedrock inference profile ID |
| `AWS_REGION` | No | `ap-south-1` | AWS region for Bedrock |

---

## Running Tests

```bash
uv run pytest -v
```

26 tests covering: config validation, API client, grouping logic, audit hook sequencing, run flow severity, and smoke imports.

---

## Project Structure

```
biller-agent/
├── agent_runtime.py          # BedrockAgentCore entrypoint (HTTP server on :8080)
├── pyproject.toml
├── src/biller_agent/
│   ├── config.py             # BillerConfig — reads env vars, validates required fields
│   ├── api_client.py         # HttpBillingApi — all HTTP calls to the .NET AgentApi
│   ├── grouping.py           # group_by_insurer — groups unbilled rows by InsuranceProfileID
│   ├── audit.py              # BillingAuditHook — logs every tool call to tblAgentAction
│   ├── ledger.py             # RunLedger — shared state accumulator across subagent calls
│   ├── subagent_ops.py       # fetch_unbilled, create_batches, scrub_batches — raw ops
│   ├── run_flow.py           # run_billing — orchestrates the full pipeline end-to-end
│   └── agents.py             # build_supervisor — wires subagents, tools, and audit hooks
└── tests/
```

### Key Design Decisions

**Ledger pattern** — `RunLedger` is a plain dataclass passed by reference through all subagent operations. It accumulates results (batch IDs, failures, error counts) so `run_flow.py` can build a complete summary at the end without re-querying the API.

**Audit hooks** — `BillingAuditHook` implements Strands' `HookProvider`. It fires on every `BeforeToolCallEvent` / `AfterToolCallEvent` and posts to `/agent/actions`. Uses a `dict[str, list[int]]` stack per tool name to handle nested and repeated tool calls correctly.

**Fallback review** — `ensure_human_review()` in `run_flow.py` guarantees a human review is always submitted even if the LLM skips calling `submit_for_review`.

**Monetary amounts** — all billing amounts use `Decimal(str(amount))`, never bare `float`, to avoid floating-point drift on financial data.

---

## .NET AgentApi — Required DB Migration

If setting up a new database, apply these migrations in order before running the agent:

```sql
-- 1. Add Actor and ParentSequence columns to tblAgentAction
-- File: DB Changes/2026-05-25-AI.tblAgentAction-add-actor-parentsequence.sql
IF COL_LENGTH('AI.tblAgentAction', 'Actor') IS NULL
    ALTER TABLE AI.tblAgentAction ADD Actor VARCHAR(100) NULL;
GO
IF COL_LENGTH('AI.tblAgentAction', 'ParentSequence') IS NULL
    ALTER TABLE AI.tblAgentAction ADD ParentSequence INT NULL;
GO

-- 2. Re-run the updated stored procedure
-- File: Database/Programmability/Procedures/AI.uspAgentActionInsert.sql

-- 3. Create the batch status procedure
-- File: Database/Programmability/Procedures/dbo.uspAgentBatchStatusGet.sql
```

Also register the agent in the DB (once per environment):
```sql
INSERT INTO AI.tblAgentRegistry (AgentCode, AgentName, Description, IsActive)
VALUES ('BILLING', 'Billing Agent', 'Automated billing pipeline agent', 1);
```

---

## Deploying to AWS Bedrock AgentCore

The `agent_runtime.py` is already structured as a BedrockAgentCoreApp. AgentCore will call `POST /invocations` with the payload — same as the local curl above.

Set these environment variables in your AgentCore deployment:
- `AGENTAPI_BASE_URL` — URL of the deployed .NET AgentApi
- `AGENTAPI_COMPANY_ID`
- `AGENTAPI_USER_ID`
- `AGENTAPI_AGENT_CODE=BILLING`
- `AWS_REGION=ap-south-1`

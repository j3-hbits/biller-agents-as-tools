# Biller Agent Dev UI — Design Spec
**Date:** 2026-05-27  
**Status:** Approved  

---

## Overview

A local developer testing page for the biller orchestrator agent. Replaces the manual `curl` command with a form + live orchestration visualizer that shows real agent events (actors, tools called, data passed) as they happen.

**Start it:** `python devui.py`  
**Open:** `http://localhost:3001`  
**No changes to existing agent code.**

---

## Architecture

```
Browser (http://localhost:3001)
    │
    ├── GET /           → devui.html (static, served by devui.py)
    ├── POST /run       → starts run_billing() in background thread
    └── GET /events/{run_id} → returns captured events + run status
         ↑ polled every 500ms while status = "running"

devui.py (Starlette + uvicorn, port 3001)
    ├── CapturingApi  wraps HttpBillingApi
    │     └── intercepts append_action → stores locally
    │         (also forwards to real backend, best-effort)
    ├── run_store: dict[run_id, RunEntry]
    │     RunEntry = {events: list, status: str, summary: str|None, error: str|None}
    └── ThreadPoolExecutor runs run_billing() off the event loop
```

---

## Files

| File | Purpose |
|------|---------|
| `devui.py` | Starlette server, `CapturingApi`, endpoints, thread runner |
| `devui.html` | Full HTML/CSS/JS page (served as static by devui.py) |

No changes to `src/biller_agent/` or `agent_runtime.py`.

---

## Component: `CapturingApi`

A thin wrapper around `HttpBillingApi` that intercepts `append_action` and stores events in memory.

```python
@dataclass
class RunEntry:
    events: list[dict] = field(default_factory=list)
    status: str = "running"          # running | complete | failed
    summary: str | None = None
    error: str | None = None
    start_ts: float = field(default_factory=time.time)  # for T+ relative display

class CapturingApi:
    def __init__(self, real: HttpBillingApi, store: dict[int, RunEntry], run_id: int)
    
    def append_action(self, run_id, sequence, action_type, *, actor, ...):
        # 1. Append event dict to store[run_id].events
        # 2. Try forwarding to real backend (swallow exceptions — dev tool)
    
    # All other methods (open_run, close_run, create_invoices, etc.)
    # delegated to self._real via __getattr__
```

Each stored event dict contains:
```json
{
  "sequence": 3,
  "actionType": "tool_call",
  "actor": "batcher_subagent",
  "toolName": "create_batches_tool",
  "input": {"query": "..."},
  "output": "Created 3 batch(es); 0 failed; 2 ungroupable.",
  "status": "success",
  "errorMessage": null,
  "modelStepLatencyMs": 891,
  "parentSequence": 2,
  "ts": 1748389812.3
}
```

---

## Endpoints

### `POST /run`
**Request body:** `{"companyId": 10, "startDate": "2026-05-15", "endDate": "2026-05-26"}`

**Flow:**
1. Build `HttpBillingApi` from env config
2. Call `api.open_run(...)` synchronously to get `run_id`
3. Wrap with `CapturingApi`, register `RunEntry` in `run_store`
4. Submit `run_billing(capturing_api, run_id, ...)` to `ThreadPoolExecutor`
5. Return `{"runId": run_id}` immediately

**On thread completion:**
- Success → `store[run_id].status = "complete"`, store summary
- Exception → `store[run_id].status = "failed"`, store error message

### `GET /events/{run_id}`
**Response:**
```json
{
  "status": "running",
  "events": [...],
  "summary": null,
  "error": null
}
```
Returns full event list every poll (browser diffs by `sequence` to detect new ones).

### `GET /`
Returns `devui.html` with `Content-Type: text/html`.

---

## Page Layout: `devui.html`

### Structure (stacked, top-to-bottom)

```
┌─────────────────────────────────────────────────────┐
│  ⬡ Biller Agent                                     │
│  Dev testing UI — real orchestration data, live      │
├─────────────────────────────────────────────────────┤
│  Company ID: [10]  Start: [2026-05-15]               │
│  End: [2026-05-26]              [▶ Run]              │
├─────────────────────────────────────────────────────┤
│  ● Running: batcher_subagent → create_batches_tool…  │  ← status bar
│                                              run #42  │
├─────────────────────────────────────────────────────┤
│  T+   │ SUPERVISOR  │ UNBILLED   │ BATCHER  │SCRUBBER│  ← swimlane
│  0ms  │ →unbilled…  │            │          │        │
│  312ms│             │ fetch…     │          │        │
│       │             │ 42 lines   │          │        │
│  1.2s │             │            │ create…  │        │
│       │             │            │ 3 batches│        │
│  1.5s │             │            │          │scrub…  │  ← active pulse
│  2.1s │ submit_rev  │            │          │        │
├─────────────────────────────────────────────────────┤
│  Run #42 Complete                                    │  ← summary panel
│  Lines: 42  Batches: 3  Errors: 0  Severity: medium  │
│  Batch IDs: [1041, 1042, 1043]                      │
└─────────────────────────────────────────────────────┘
```

### Swimlane column → actor mapping

| Column | `actor` value |
|--------|--------------|
| Supervisor | `supervisor` |
| Unbilled | `unbilled_subagent` |
| Batcher | `batcher_subagent` |
| Scrubber | `scrubber_subagent` |

Each **event cell** shows:
- Tool name (bold, colour-coded by actor)
- **Data callout**: key numbers extracted from `output` string (see below)
- Latency badge + success/error badge

### Data callout extraction (JS, from `output` field)

| `toolName` | Extracted callout |
|---|---|
| `fetch_unbilled_tool` | `N lines · truncated: false` |
| `create_batches_tool` | `N batches · M failed · K ungroupable` |
| `scrub_tool` | `N scrub errors` |
| `submit_for_review` | `severity: X` (from `input.severity`) |
| `unbilled_subagent` (supervisor level) | short output preview |
| others | `output` truncated to 80 chars |

All data is parsed client-side from the existing `output`/`input` fields — no extra API endpoints needed.

### Active column animation

While `status = "running"`, the column matching the last received event's `actor` gets a pulsing coloured left-border. Removed on completion.

### Summary panel

Hidden until `status = "complete"` or `"failed"`. Shows:
- 4 stat tiles: unbilled line count, batches created, scrub errors, severity badge
- Full summary string
- Batch IDs list
- Error message (if failed)

---

## Polling loop (JS)

```javascript
// After POST /run returns runId:
let lastSeq = 0;
const poll = setInterval(async () => {
    const data = await fetch(`/events/${runId}`).then(r => r.json());
    const newEvents = data.events.filter(e => e.sequence > lastSeq);
    newEvents.forEach(renderEvent);
    lastSeq = Math.max(lastSeq, ...data.events.map(e => e.sequence), 0);
    updateStatusBar(data);
    if (data.status !== 'running') {
        clearInterval(poll);
        showSummary(data);
    }
}, 500);
```

---

## Error handling

| Scenario | Behaviour |
|----------|-----------|
| `run_billing` throws | Thread catches exception, sets `status = "failed"`, stores error. Browser shows error in status bar + summary panel. |
| `append_action` forward to real backend fails | Swallowed silently — local capture still works. |
| Browser polls non-existent `run_id` | Returns `404`. JS shows "Run not found". |
| Run already in progress | `POST /run` creates a new independent run. No limit. |

---

## Running

```bash
# From project root
python devui.py

# or explicitly:
.venv/bin/uvicorn devui:app --port 3001 --reload
```

Requires env vars already set for the real agent (`BILLER_API_BASE_URL`, `BILLER_AGENT_CODE`, `BILLER_MODEL_ID`, `BILLER_REGION`).

---

## Setup note

Add `.superpowers/` to `.gitignore` (brainstorming mockups live there — not source code).

---

## Out of scope

- Authentication / access control (dev-only tool)
- Persisting runs across server restarts (in-memory only)
- Multiple simultaneous companies / isolation
- Replaying historical runs

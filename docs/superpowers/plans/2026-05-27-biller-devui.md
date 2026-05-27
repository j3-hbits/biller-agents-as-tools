# Biller Agent Dev UI — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a two-file local dev UI (`devui.py` + `devui.html`) that lets you trigger the biller orchestrator via a form and watch real agent events animate into a swimlane as they happen.

**Architecture:** A Starlette server wraps `HttpBillingApi` with a `CapturingApi` that intercepts every `append_action` audit event and stores it in memory. The browser polls `GET /events/{run_id}` every 500ms and renders new events as animated rows in a per-agent swimlane. No changes to existing agent code.

**Tech Stack:** Python 3.12, Starlette (already installed via strands-agents), uvicorn (already installed), vanilla JS + HTML/CSS (no build step), pytest for `CapturingApi` unit tests.

---

## File Map

| File | Action | Responsibility |
|------|--------|----------------|
| `.gitignore` | Modify | Add `.superpowers/` (brainstorm files) |
| `devui.py` | Create | `RunEntry`, `CapturingApi`, Starlette app, 3 endpoints, thread runner |
| `devui.html` | Create | Form, status bar, swimlane, summary panel, all CSS + JS |
| `tests/test_devui.py` | Create | Unit tests for `CapturingApi` |

---

## Task 1: Update .gitignore

**Files:** Modify: `.gitignore`

- [ ] **Step 1: Check for existing .gitignore**

  ```bash
  ls .gitignore 2>/dev/null && echo "exists" || echo "missing"
  ```

- [ ] **Step 2: Add .superpowers/ entry**

  If `.gitignore` exists, append to it. If it doesn't, create it.

  ```bash
  echo '.superpowers/' >> .gitignore
  ```

- [ ] **Step 3: Commit**

  ```bash
  git add .gitignore
  git commit -m "chore: ignore .superpowers/ brainstorm dir"
  ```

---

## Task 2: CapturingApi — tests first, then implementation

**Files:**
- Create: `tests/test_devui.py`
- Create: `devui.py` (partial — `RunEntry` + `CapturingApi` only, no server yet)

### Background

`CapturingApi` wraps `HttpBillingApi`. Its only special behaviour is `append_action`: it stores the event locally AND forwards it to the real backend (swallowing any backend error). Every other method (`open_run`, `close_run`, `create_invoices`, etc.) is delegated to the real object via `__getattr__`.

- [ ] **Step 1: Write failing tests**

  Create `tests/test_devui.py`:

  ```python
  import time
  from unittest.mock import MagicMock, call
  import pytest

  # devui.py is at project root — importable directly when pytest runs from there
  from devui import CapturingApi, RunEntry


  # ── helpers ────────────────────────────────────────────────────────────────────

  def _store_with_entry(run_id: int) -> dict:
      return {run_id: RunEntry()}


  def _make_api(run_id: int = 1):
      real = MagicMock()
      store = _store_with_entry(run_id)
      return CapturingApi(real, store, run_id=run_id), real, store


  # ── capture tests ──────────────────────────────────────────────────────────────

  def test_append_action_stores_event():
      api, _, store = _make_api(run_id=1)
      api.append_action(
          1, sequence=3, action_type="tool_call",
          actor="supervisor", tool_name="unbilled_subagent",
          input={"query": "fetch"},
          output="Fetched 42 unbilled lines (truncated=False).",
          status="success",
          model_step_latency_ms=312,
      )
      assert len(store[1].events) == 1
      ev = store[1].events[0]
      assert ev["sequence"] == 3
      assert ev["actor"] == "supervisor"
      assert ev["toolName"] == "unbilled_subagent"
      assert ev["output"] == "Fetched 42 unbilled lines (truncated=False)."
      assert ev["status"] == "success"
      assert ev["modelStepLatencyMs"] == 312
      assert isinstance(ev["ts"], float)


  def test_append_action_still_stores_when_backend_raises():
      api, real, store = _make_api(run_id=2)
      real.append_action.side_effect = RuntimeError("backend unreachable")

      # Must not raise
      api.append_action(2, sequence=1, action_type="tool_call", actor="supervisor")

      assert len(store[2].events) == 1


  def test_append_action_forwards_to_real_backend():
      api, real, store = _make_api(run_id=3)
      api.append_action(
          3, sequence=5, action_type="tool_call",
          actor="batcher_subagent", tool_name="create_batches_tool",
          input={"query": "batch"}, output="Created 3 batch(es); 0 failed.",
          status="success",
      )
      real.append_action.assert_called_once()
      _, kwargs = real.append_action.call_args
      assert kwargs["actor"] == "batcher_subagent"
      assert kwargs["tool_name"] == "create_batches_tool"


  def test_append_action_stores_multiple_events_in_order():
      api, _, store = _make_api(run_id=4)
      for seq in [1, 2, 3]:
          api.append_action(4, sequence=seq, action_type="tool_call", actor="supervisor")
      seqs = [e["sequence"] for e in store[4].events]
      assert seqs == [1, 2, 3]


  # ── delegation tests ───────────────────────────────────────────────────────────

  def test_other_methods_delegated_to_real():
      api, real, _ = _make_api(run_id=5)
      real.open_run.return_value = {"runId": 99}

      result = api.open_run("BILLING", "ad_hoc", metadata={"startDate": "2026-05-15"})

      real.open_run.assert_called_once_with("BILLING", "ad_hoc", metadata={"startDate": "2026-05-15"})
      assert result == {"runId": 99}


  def test_close_run_delegated():
      api, real, _ = _make_api(run_id=6)
      real.close_run.return_value = {}

      api.close_run(6, status="NeedsReview", summary="3 batches")

      real.close_run.assert_called_once_with(6, status="NeedsReview", summary="3 batches")


  # ── RunEntry defaults ──────────────────────────────────────────────────────────

  def test_run_entry_defaults():
      entry = RunEntry()
      assert entry.status == "running"
      assert entry.events == []
      assert entry.summary is None
      assert entry.error is None
      assert isinstance(entry.start_ts, float)
      assert entry.start_ts <= time.time()
  ```

- [ ] **Step 2: Run tests — expect ImportError (devui.py doesn't exist yet)**

  ```bash
  .venv/bin/pytest tests/test_devui.py -v 2>&1 | head -20
  ```

  Expected: `ModuleNotFoundError: No module named 'devui'`

- [ ] **Step 3: Create devui.py with RunEntry and CapturingApi**

  Create `devui.py` with exactly this content (server endpoints come in Task 3):

  ```python
  """
  Biller Agent Dev UI
  ===================
  Start: python devui.py
  Open:  http://localhost:3001
  Requires: AGENTAPI_BASE_URL env var (and optionally BILLER_AGENT_CODE, BILLER_MODEL_ID, AWS_REGION)
  """
  from __future__ import annotations

  import logging
  import time
  from concurrent.futures import ThreadPoolExecutor
  from dataclasses import dataclass, field
  from pathlib import Path
  from typing import Any

  log = logging.getLogger("devui")

  # ── RunEntry ──────────────────────────────────────────────────────────────────

  @dataclass
  class RunEntry:
      events: list[dict] = field(default_factory=list)
      status: str = "running"          # running | complete | failed
      summary: str | None = None
      error: str | None = None
      start_ts: float = field(default_factory=time.time)


  # ── CapturingApi ──────────────────────────────────────────────────────────────

  class CapturingApi:
      """Wraps HttpBillingApi: captures every append_action locally, forwards best-effort."""

      def __init__(self, real: Any, store: dict[int, RunEntry], run_id: int) -> None:
          self._real = real
          self._store = store
          self._run_id = run_id

      def append_action(
          self,
          run_id: int,
          sequence: int,
          action_type: str,
          *,
          actor: str,
          parent_sequence: int | None = None,
          tool_name: str | None = None,
          input: Any = None,
          output: Any = None,
          decision_rationale: str | None = None,
          status: str = "success",
          error_message: str | None = None,
          model_step_latency_ms: int | None = None,
      ) -> dict:
          self._store[run_id].events.append({
              "sequence": sequence,
              "actionType": action_type,
              "actor": actor,
              "toolName": tool_name,
              "input": input,
              "output": output,
              "status": status,
              "errorMessage": error_message,
              "modelStepLatencyMs": model_step_latency_ms,
              "parentSequence": parent_sequence,
              "ts": time.time(),
          })
          try:
              return self._real.append_action(
                  run_id, sequence, action_type,
                  actor=actor,
                  parent_sequence=parent_sequence,
                  tool_name=tool_name,
                  input=input,
                  output=output,
                  decision_rationale=decision_rationale,
                  status=status,
                  error_message=error_message,
                  model_step_latency_ms=model_step_latency_ms,
              )
          except Exception as exc:
              log.debug("append_action forward failed (non-fatal): %s", exc)
              return {}

      def __getattr__(self, name: str) -> Any:
          return getattr(self._real, name)
  ```

- [ ] **Step 4: Run tests — expect all passing**

  ```bash
  .venv/bin/pytest tests/test_devui.py -v
  ```

  Expected output (all green):
  ```
  tests/test_devui.py::test_append_action_stores_event PASSED
  tests/test_devui.py::test_append_action_still_stores_when_backend_raises PASSED
  tests/test_devui.py::test_append_action_forwards_to_real_backend PASSED
  tests/test_devui.py::test_append_action_stores_multiple_events_in_order PASSED
  tests/test_devui.py::test_other_methods_delegated_to_real PASSED
  tests/test_devui.py::test_close_run_delegated PASSED
  tests/test_devui.py::test_run_entry_defaults PASSED

  7 passed
  ```

- [ ] **Step 5: Commit**

  ```bash
  git add tests/test_devui.py devui.py
  git commit -m "feat: add CapturingApi + RunEntry with tests"
  ```

---

## Task 3: Starlette server — all three endpoints

**Files:** Modify: `devui.py` (append server code)

### Background

Three endpoints:
- `GET /` → serves `devui.html` from the same directory as `devui.py`
- `POST /run` → opens a run on the real backend, wraps with `CapturingApi`, runs `run_billing` in a thread, returns `{"runId": N}` immediately
- `GET /events/{run_id}` → returns `{status, events, summary, error, startTs}` from `run_store`

The thread worker calls `run_billing(capturing, run_id, ...)` then calls `capturing.close_run(...)` — mirroring what `agent_runtime.py` does.

`BillerConfig.from_env()` reads: `AGENTAPI_BASE_URL` (required), `BILLER_AGENT_CODE` (default `"BILLING"`), `BILLER_MODEL_ID` (default `"apac.amazon.nova-pro-v1:0"`), `AWS_REGION` (default `"ap-south-1"`).

- [ ] **Step 1: Append server code to devui.py**

  Open `devui.py` and append everything after the `CapturingApi` class:

  ```python
  # ── server ────────────────────────────────────────────────────────────────────
  # (add these imports at the top of devui.py alongside existing ones)
  import asyncio
  import json

  import uvicorn
  from starlette.applications import Starlette
  from starlette.requests import Request
  from starlette.responses import FileResponse, JSONResponse
  from starlette.routing import Route

  from biller_agent.api_client import HttpBillingApi
  from biller_agent.config import BillerConfig
  from biller_agent.run_flow import run_billing
  ```

  Then at the bottom of `devui.py`, add:

  ```python
  # ── in-memory store + thread pool ─────────────────────────────────────────────

  run_store: dict[int, RunEntry] = {}
  _executor = ThreadPoolExecutor(max_workers=4)


  # ── background worker ─────────────────────────────────────────────────────────

  def _run_worker(
      run_id: int,
      capturing: CapturingApi,
      start_date: str,
      end_date: str,
      model_id: str,
      region: str,
      company_id: int,
  ) -> None:
      """Runs run_billing in a thread; updates RunEntry on completion or failure."""
      try:
          summary = run_billing(
              capturing, run_id, start_date, end_date, model_id, region, company_id
          )
          capturing.close_run(run_id, status="NeedsReview", summary=summary)
          run_store[run_id].status = "complete"
          run_store[run_id].summary = summary
      except Exception as exc:
          log.exception("run_billing failed for run %d", run_id)
          try:
              capturing.close_run(run_id, status="Failed", error_message=str(exc))
          except Exception:
              pass
          run_store[run_id].status = "failed"
          run_store[run_id].error = str(exc)


  # ── endpoints ─────────────────────────────────────────────────────────────────

  async def get_index(request: Request) -> FileResponse:
      return FileResponse(Path(__file__).parent / "devui.html")


  async def post_run(request: Request) -> JSONResponse:
      body = await request.json()
      company_id = int(body["companyId"])
      start_date = str(body["startDate"])
      end_date = str(body["endDate"])

      cfg = BillerConfig.from_env()
      real_api = HttpBillingApi(base_url=cfg.api_base_url, company_id=company_id)
      run_meta = real_api.open_run(
          agent_code=cfg.agent_code,
          trigger_type="ad_hoc",
          metadata={"startDate": start_date, "endDate": end_date},
      )
      run_id = int(run_meta["runId"])

      run_store[run_id] = RunEntry()
      capturing = CapturingApi(real_api, run_store, run_id=run_id)

      loop = asyncio.get_event_loop()
      loop.run_in_executor(
          _executor,
          _run_worker,
          run_id, capturing, start_date, end_date,
          cfg.model_id, cfg.region, company_id,
      )

      return JSONResponse({"runId": run_id})


  async def get_events(request: Request) -> JSONResponse:
      run_id = int(request.path_params["run_id"])
      entry = run_store.get(run_id)
      if entry is None:
          return JSONResponse({"error": "Run not found"}, status_code=404)
      return JSONResponse({
          "status": entry.status,
          "events": entry.events,
          "summary": entry.summary,
          "error": entry.error,
          "startTs": entry.start_ts,
      })


  # ── app ───────────────────────────────────────────────────────────────────────

  app = Starlette(routes=[
      Route("/", get_index),
      Route("/run", post_run, methods=["POST"]),
      Route("/events/{run_id:int}", get_events),
  ])

  if __name__ == "__main__":
      logging.basicConfig(
          level=logging.INFO,
          format="%(asctime)s %(levelname)s %(name)s: %(message)s",
      )
      uvicorn.run(app, host="127.0.0.1", port=3001, log_level="info")
  ```

- [ ] **Step 2: Verify all the imports are at the top of devui.py**

  The final import block at the top of `devui.py` should be:

  ```python
  from __future__ import annotations

  import asyncio
  import logging
  import time
  from concurrent.futures import ThreadPoolExecutor
  from dataclasses import dataclass, field
  from pathlib import Path
  from typing import Any

  import uvicorn
  from starlette.applications import Starlette
  from starlette.requests import Request
  from starlette.responses import FileResponse, JSONResponse
  from starlette.routing import Route

  from biller_agent.api_client import HttpBillingApi
  from biller_agent.config import BillerConfig
  from biller_agent.run_flow import run_billing
  ```

- [ ] **Step 3: Check the module imports correctly (no syntax errors)**

  ```bash
  .venv/bin/python -c "import devui; print('ok')"
  ```

  Expected: `ok`

- [ ] **Step 4: Run existing tests to make sure nothing broke**

  ```bash
  .venv/bin/pytest tests/test_devui.py -v
  ```

  Expected: 7 passed.

- [ ] **Step 5: Commit**

  ```bash
  git add devui.py
  git commit -m "feat: add Starlette server endpoints to devui"
  ```

---

## Task 4: devui.html — shell, CSS, form panel, status bar

**Files:** Create: `devui.html`

### Background

This task creates the HTML skeleton with full CSS and the top two sections: the form panel and the status bar. The swimlane and summary are added in Tasks 5–6. The page starts with the status bar, swimlane, and summary hidden — they appear progressively as the run proceeds.

- [ ] **Step 1: Create devui.html**

  ```html
  <!DOCTYPE html>
  <html lang="en">
  <head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Biller Agent Dev UI</title>
  <style>
  /* ── reset + base ────────────────────────────────────────────────────────── */
  *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: #0b0f1a;
    color: #cbd5e1;
    font-family: 'SF Mono', 'Fira Code', 'Cascadia Code', monospace;
    font-size: 13px;
    padding: 24px 28px;
    min-height: 100vh;
  }

  /* ── page header ─────────────────────────────────────────────────────────── */
  .page-title { color: #7dd3fc; font-size: 18px; font-weight: 700; margin-bottom: 3px; letter-spacing: 0.05em; }
  .page-sub   { color: #475569; font-size: 11px; margin-bottom: 22px; }

  /* ── form panel ──────────────────────────────────────────────────────────── */
  .form-panel {
    background: #111827;
    border: 1px solid #1e2d40;
    border-radius: 10px;
    padding: 18px 22px;
    display: flex;
    align-items: flex-end;
    gap: 20px;
    flex-wrap: wrap;
    margin-bottom: 16px;
  }
  .field { display: flex; flex-direction: column; gap: 5px; }
  .field label { color: #64748b; font-size: 10px; text-transform: uppercase; letter-spacing: 0.08em; }
  .field input {
    background: #0f1623;
    border: 1px solid #1e3a5f;
    border-radius: 6px;
    color: #e2e8f0;
    padding: 8px 11px;
    font-family: inherit;
    font-size: 13px;
    outline: none;
    transition: border-color 0.15s;
  }
  .field input:focus { border-color: #3b82f6; }
  #company-id   { width: 110px; }
  #start-date,
  #end-date     { width: 152px; }
  #run-btn {
    background: #2563eb;
    border: none;
    border-radius: 6px;
    color: white;
    cursor: pointer;
    font-family: inherit;
    font-size: 13px;
    font-weight: 600;
    padding: 9px 22px;
    transition: background 0.15s, opacity 0.15s;
    letter-spacing: 0.03em;
    height: 36px;
  }
  #run-btn:hover:not(:disabled) { background: #3b82f6; }
  #run-btn:disabled { opacity: 0.45; cursor: not-allowed; }

  /* ── status bar ──────────────────────────────────────────────────────────── */
  #status-bar {
    display: none;
    align-items: center;
    gap: 10px;
    margin-bottom: 16px;
    padding: 9px 15px;
    background: #0f1623;
    border: 1px solid #1e3a5f;
    border-radius: 7px;
    font-size: 11px;
  }
  #status-bar.visible { display: flex; }
  .pulse {
    width: 8px; height: 8px; border-radius: 50%;
    background: #3b82f6; flex-shrink: 0;
    animation: pulse 1.2s ease-in-out infinite;
  }
  .pulse.done  { background: #4ade80; animation: none; }
  .pulse.error { background: #f87171; animation: none; }
  @keyframes pulse { 0%,100%{opacity:1;transform:scale(1)} 50%{opacity:.4;transform:scale(.85)} }
  #status-text { color: #93c5fd; }
  #status-run-id { color: #334155; margin-left: auto; font-size: 10px; }

  /* ── swimlane table ──────────────────────────────────────────────────────── */
  #swimlane-wrap {
    display: none;
    margin-bottom: 16px;
    border: 1px solid #1e2d40;
    border-radius: 10px;
    overflow: hidden;
  }
  #swimlane-wrap.visible { display: block; }
  #swimlane { width: 100%; border-collapse: collapse; }

  /* header row */
  #swimlane thead th {
    padding: 10px 10px;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    border-bottom: 1px solid #1e2d40;
  }
  th.col-time       { background: #0b0f1a; color: #334155; width: 62px; text-align: right; padding-right: 12px; }
  th.col-supervisor { background: #0d1f3c; color: #7dd3fc; border-left: 1px solid #1e2d40; }
  th.col-unbilled   { background: #0a1f14; color: #4ade80; border-left: 1px solid #1e2d40; }
  th.col-batcher    { background: #180f2e; color: #a78bfa; border-left: 1px solid #1e2d40; }
  th.col-scrubber   { background: #1e1508; color: #f59e0b; border-left: 1px solid #1e2d40; }

  /* body cells */
  #swimlane tbody td { border-bottom: 1px solid #0f1420; padding: 8px 8px; vertical-align: top; }
  td.cell-time       { background: #0b0f1a; color: #334155; font-size: 10px; text-align: right; padding-right: 12px; padding-top: 13px; width: 62px; }
  td.cell-supervisor { background: #090f1c; border-left: 1px solid #141f35; }
  td.cell-unbilled   { background: #060f09; border-left: 1px solid #0f1f11; }
  td.cell-batcher    { background: #0d0916; border-left: 1px solid #1a0f2a; }
  td.cell-scrubber   { background: #0f0b05; border-left: 1px solid #1e1408; }
  td.cell-empty      { }

  /* active column: pulsing left border on the last row's active cell */
  td.cell-active::after {
    content: '';
    position: absolute;
    inset: 0;
    pointer-events: none;
  }
  td.cell-supervisor.cell-active { position: relative; border-left: 2px solid #3b82f6 !important; animation: colPulse 1.4s ease-in-out infinite; }
  td.cell-unbilled.cell-active   { position: relative; border-left: 2px solid #4ade80 !important; animation: colPulse 1.4s ease-in-out infinite; }
  td.cell-batcher.cell-active    { position: relative; border-left: 2px solid #a78bfa !important; animation: colPulse 1.4s ease-in-out infinite; }
  td.cell-scrubber.cell-active   { position: relative; border-left: 2px solid #f59e0b !important; animation: colPulse 1.4s ease-in-out infinite; }
  @keyframes colPulse { 0%,100%{opacity:1} 50%{opacity:.25} }

  /* ── event card (inside a td) ────────────────────────────────────────────── */
  .event-card {
    border-radius: 5px;
    padding: 7px 9px;
    line-height: 1.55;
    animation: fadeSlideIn 0.3s ease forwards;
    opacity: 0;
  }
  @keyframes fadeSlideIn {
    from { opacity:0; transform: translateY(5px); }
    to   { opacity:1; transform: translateY(0); }
  }
  .ev-supervisor { background: #0d1f3c; border: 1px solid #1e4080; }
  .ev-unbilled   { background: #0a1f14; border: 1px solid #14532d; }
  .ev-batcher    { background: #180f2e; border: 1px solid #3b0764; }
  .ev-scrubber   { background: #1e1508; border: 1px solid #78350f; }

  .ev-tool { font-weight: 700; font-size: 10px; display: block; margin-bottom: 3px; }
  .ev-tool.supervisor { color: #7dd3fc; }
  .ev-tool.unbilled   { color: #4ade80; }
  .ev-tool.batcher    { color: #a78bfa; }
  .ev-tool.scrubber   { color: #f59e0b; }

  .ev-callout { color: #94a3b8; font-size: 10px; display: block; margin-bottom: 4px; }
  .ev-callout strong { color: #e2e8f0; }

  .ev-meta { display: flex; gap: 7px; align-items: center; flex-wrap: wrap; }
  .ev-latency { color: #475569; font-size: 9px; }
  .ev-badge { font-size: 9px; padding: 1px 5px; border-radius: 3px; font-weight: 600; }
  .ev-badge.success { background: #14532d; color: #4ade80; }
  .ev-badge.error   { background: #7f1d1d; color: #f87171; }

  /* ── summary panel ───────────────────────────────────────────────────────── */
  #summary-panel {
    display: none;
    background: #111827;
    border: 1px solid #1e2d40;
    border-radius: 10px;
    padding: 18px 22px;
  }
  #summary-panel.visible { display: block; }
  .summary-title { color: #7dd3fc; font-size: 11px; text-transform: uppercase; letter-spacing: 0.08em; margin-bottom: 14px; }
  .summary-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 14px; }
  .stat-label { color: #475569; font-size: 9px; text-transform: uppercase; letter-spacing: 0.06em; margin-bottom: 3px; }
  .stat-value { color: #e2e8f0; font-size: 22px; font-weight: 700; line-height: 1; }
  .stat-unit  { color: #64748b; font-size: 10px; margin-left: 3px; }
  .sev-badge  { display: inline-block; padding: 2px 10px; border-radius: 4px; font-size: 12px; font-weight: 700; }
  .sev-low    { background: #14532d; color: #4ade80; }
  .sev-medium { background: #78350f; color: #fcd34d; }
  .sev-high   { background: #7f1d1d; color: #f87171; }
  .summary-text { color: #64748b; font-size: 11px; line-height: 1.6; margin-top: 10px; }
  .error-text   { color: #f87171; font-size: 11px; line-height: 1.6; margin-top: 10px; }
  </style>
  </head>
  <body>

  <!-- Header -->
  <div class="page-title">⬡ Biller Agent</div>
  <div class="page-sub">Dev testing UI — real orchestration data, live</div>

  <!-- Form -->
  <div class="form-panel">
    <div class="field">
      <label for="company-id">Company ID</label>
      <input id="company-id" type="number" value="10" min="1">
    </div>
    <div class="field">
      <label for="start-date">Start Date</label>
      <input id="start-date" type="date" value="2026-05-15">
    </div>
    <div class="field">
      <label for="end-date">End Date</label>
      <input id="end-date" type="date" value="2026-05-26">
    </div>
    <button id="run-btn" onclick="startRun()">▶ Run</button>
  </div>

  <!-- Status bar -->
  <div id="status-bar">
    <div id="status-dot" class="pulse"></div>
    <span id="status-text">Starting…</span>
    <span id="status-run-id"></span>
  </div>

  <!-- Swimlane -->
  <div id="swimlane-wrap">
    <table id="swimlane">
      <thead>
        <tr>
          <th class="col-time">T+</th>
          <th class="col-supervisor">Supervisor</th>
          <th class="col-unbilled">Unbilled</th>
          <th class="col-batcher">Batcher</th>
          <th class="col-scrubber">Scrubber</th>
        </tr>
      </thead>
      <tbody id="swimlane-body"></tbody>
    </table>
  </div>

  <!-- Summary -->
  <div id="summary-panel">
    <div class="summary-title" id="summary-title">Run Complete</div>
    <div class="summary-grid">
      <div>
        <div class="stat-label">Unbilled Lines</div>
        <div class="stat-value" id="stat-lines">—</div>
      </div>
      <div>
        <div class="stat-label">Batches Created</div>
        <div class="stat-value" id="stat-batches">—</div>
      </div>
      <div>
        <div class="stat-label">Scrub Errors</div>
        <div class="stat-value" id="stat-errors">—</div>
      </div>
      <div>
        <div class="stat-label">Severity</div>
        <div class="stat-value" id="stat-severity">—</div>
      </div>
    </div>
    <div id="summary-text" class="summary-text"></div>
    <div id="error-text"   class="error-text"   style="display:none"></div>
  </div>

  <script>
  // ── state ──────────────────────────────────────────────────────────────────
  let currentRunId  = null;
  let pollInterval  = null;
  let lastSeq       = 0;
  let runStartTs    = null;
  let activeRowCols = [];   // td elements that have cell-active class

  // ── actor helpers ──────────────────────────────────────────────────────────
  const ACTOR_ORDER = ['supervisor', 'unbilled_subagent', 'batcher_subagent', 'scrubber_subagent'];

  function actorClass(actor) {
    if (actor === 'supervisor')        return 'supervisor';
    if (actor === 'unbilled_subagent') return 'unbilled';
    if (actor === 'batcher_subagent')  return 'batcher';
    if (actor === 'scrubber_subagent') return 'scrubber';
    return 'supervisor';
  }

  // ── data callout extraction ────────────────────────────────────────────────
  function extractCallout(toolName, input, output) {
    const out = typeof output === 'string' ? output
              : output != null ? JSON.stringify(output) : '';
    const inp = (typeof input === 'object' && input !== null) ? input : {};

    if (toolName === 'fetch_unbilled_tool') {
      const m = out.match(/(\d+) unbilled/);
      const trunc = /truncated=True|truncated: ?true/i.test(out);
      return m ? `<strong>${m[1]}</strong> lines · truncated: <strong>${trunc}</strong>` : _esc(out).slice(0, 80);
    }
    if (toolName === 'create_batches_tool') {
      const b = out.match(/Created (\d+)/);
      const f = out.match(/(\d+) failed/);
      const u = out.match(/(\d+) ungroupable/);
      const parts = [];
      if (b) parts.push(`<strong>${b[1]}</strong> batches`);
      if (f) parts.push(`<strong>${f[1]}</strong> failed`);
      if (u) parts.push(`<strong>${u[1]}</strong> ungroupable`);
      return parts.length ? parts.join(' · ') : _esc(out).slice(0, 80);
    }
    if (toolName === 'scrub_tool') {
      const m = out.match(/(\d+)/);
      return m ? `<strong>${m[1]}</strong> scrub errors` : _esc(out).slice(0, 80);
    }
    if (toolName === 'submit_for_review') {
      const sev = inp.severity || '?';
      return `severity: <strong>${_esc(sev)}</strong>`;
    }
    // default: short output preview
    return _esc(out.slice(0, 80)) || '—';
  }

  function _esc(s) {
    return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
  }

  // ── time formatting ────────────────────────────────────────────────────────
  function formatRelTime(ts, startTs) {
    const ms = Math.round((ts - startTs) * 1000);
    if (ms < 1000)  return ms + 'ms';
    if (ms < 60000) return (ms / 1000).toFixed(1) + 's';
    return Math.floor(ms / 60000) + 'm' + Math.round((ms % 60000) / 1000) + 's';
  }

  // ── event rendering ────────────────────────────────────────────────────────
  function renderEvent(ev) {
    const tbody = document.getElementById('swimlane-body');
    const tr = document.createElement('tr');
    const cls = actorClass(ev.actor);

    // T+ cell
    const tdTime = document.createElement('td');
    tdTime.className = 'cell-time';
    tdTime.textContent = formatRelTime(ev.ts, runStartTs);
    tr.appendChild(tdTime);

    // Clear previous active-column markers
    clearActiveColumns();

    // One td per actor column
    ACTOR_ORDER.forEach(actor => {
      const td = document.createElement('td');
      const colCls = actorClass(actor);
      td.className = `cell-${colCls}`;

      if (ev.actor === actor) {
        // Build the event card
        const card = document.createElement('div');
        card.className = `event-card ev-${cls}`;

        const toolLabel = document.createElement('span');
        toolLabel.className = `ev-tool ${cls}`;
        toolLabel.textContent = ev.toolName || ev.actionType || '—';
        card.appendChild(toolLabel);

        const callout = document.createElement('span');
        callout.className = 'ev-callout';
        callout.innerHTML = extractCallout(ev.toolName, ev.input, ev.output);
        card.appendChild(callout);

        const meta = document.createElement('div');
        meta.className = 'ev-meta';
        const latEl = document.createElement('span');
        latEl.className = 'ev-latency';
        latEl.textContent = ev.modelStepLatencyMs != null ? `${ev.modelStepLatencyMs}ms` : `seq:${ev.sequence}`;
        meta.appendChild(latEl);
        const badgeEl = document.createElement('span');
        badgeEl.className = `ev-badge ${ev.status === 'error' ? 'error' : 'success'}`;
        badgeEl.textContent = ev.status === 'error' ? '✗ error' : '✓';
        meta.appendChild(badgeEl);
        card.appendChild(meta);

        td.appendChild(card);

        // Mark as active column (running indicator)
        td.classList.add('cell-active');
        activeRowCols.push(td);
      }

      tr.appendChild(td);
    });

    tbody.appendChild(tr);
    tr.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function clearActiveColumns() {
    activeRowCols.forEach(td => td.classList.remove('cell-active'));
    activeRowCols = [];
  }

  // ── status bar ─────────────────────────────────────────────────────────────
  function showStatusBar(text, runId) {
    const bar = document.getElementById('status-bar');
    bar.classList.add('visible');
    document.getElementById('status-text').textContent = text;
    if (runId) document.getElementById('status-run-id').textContent = `run #${runId}`;
  }

  function updateStatusBar(data) {
    const dot  = document.getElementById('status-dot');
    const text = document.getElementById('status-text');
    if (data.status === 'running') {
      const last = data.events[data.events.length - 1];
      const desc = last ? `${last.actor} → ${last.toolName || last.actionType}` : 'running…';
      text.textContent = desc;
      dot.className = 'pulse';
    } else if (data.status === 'complete') {
      text.textContent = 'Complete';
      dot.className = 'pulse done';
    } else {
      text.textContent = 'Failed: ' + (data.error || 'unknown error');
      dot.className = 'pulse error';
    }
  }

  // ── summary panel ──────────────────────────────────────────────────────────
  function showSummary(data) {
    clearActiveColumns();

    let lines = '—', batches = '—', errors = '—', severity = '—';
    for (const ev of data.events) {
      const out = typeof ev.output === 'string' ? ev.output : '';
      if (ev.toolName === 'fetch_unbilled_tool') {
        const m = out.match(/(\d+) unbilled/);  if (m) lines = m[1];
      }
      if (ev.toolName === 'create_batches_tool') {
        const m = out.match(/Created (\d+)/);   if (m) batches = m[1];
      }
      if (ev.toolName === 'scrub_tool') {
        const m = out.match(/(\d+)/);           if (m) errors = m[1];
      }
      if (ev.toolName === 'submit_for_review') {
        const inp = (typeof ev.input === 'object' && ev.input) ? ev.input : {};
        if (inp.severity) severity = inp.severity;
      }
    }

    document.getElementById('stat-lines').textContent   = lines;
    document.getElementById('stat-batches').textContent = batches;
    document.getElementById('stat-errors').textContent  = errors;

    const sevEl = document.getElementById('stat-severity');
    const sevMap = { low: 'sev-low', medium: 'sev-medium', high: 'sev-high' };
    sevEl.innerHTML = severity !== '—'
      ? `<span class="sev-badge ${sevMap[severity] || 'sev-medium'}">${severity}</span>`
      : '—';

    const panel = document.getElementById('summary-panel');
    if (data.status === 'complete') {
      document.getElementById('summary-title').textContent = `Run #${currentRunId} — Complete`;
      document.getElementById('summary-text').textContent = data.summary || '';
    } else {
      document.getElementById('summary-title').textContent = `Run #${currentRunId} — Failed`;
      const errEl = document.getElementById('error-text');
      errEl.style.display = 'block';
      errEl.textContent = data.error || 'Unknown error';
    }
    panel.classList.add('visible');
  }

  // ── polling ────────────────────────────────────────────────────────────────
  function startPolling(runId) {
    lastSeq = 0;
    pollInterval = setInterval(async () => {
      let data;
      try {
        data = await fetch(`/events/${runId}`).then(r => r.json());
      } catch (e) {
        document.getElementById('status-text').textContent = 'Connection error — retrying…';
        return;
      }

      const newEvents = data.events.filter(e => e.sequence > lastSeq);
      newEvents.forEach(ev => renderEvent(ev));
      if (data.events.length) {
        lastSeq = Math.max(...data.events.map(e => e.sequence));
      }

      updateStatusBar(data);

      if (data.status !== 'running') {
        clearInterval(pollInterval);
        pollInterval = null;
        showSummary(data);
        document.getElementById('run-btn').disabled = false;
      }
    }, 500);
  }

  // ── start run ──────────────────────────────────────────────────────────────
  async function startRun() {
    // Reset UI
    document.getElementById('run-btn').disabled = true;
    document.getElementById('swimlane-body').innerHTML = '';
    document.getElementById('summary-panel').classList.remove('visible');
    document.getElementById('error-text').style.display = 'none';
    document.getElementById('summary-text').textContent = '';
    document.getElementById('swimlane-wrap').classList.add('visible');
    clearActiveColumns();

    showStatusBar('Starting run…');

    const body = {
      companyId: parseInt(document.getElementById('company-id').value, 10),
      startDate: document.getElementById('start-date').value,
      endDate:   document.getElementById('end-date').value,
    };

    let runId;
    try {
      const resp = await fetch('/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (!resp.ok) {
        const err = await resp.text();
        showStatusBar(`Error starting run: ${err}`);
        document.getElementById('run-btn').disabled = false;
        return;
      }
      const data = await resp.json();
      runId = data.runId;
    } catch (e) {
      showStatusBar(`Network error: ${e.message}`);
      document.getElementById('run-btn').disabled = false;
      return;
    }

    currentRunId = runId;
    runStartTs   = Date.now() / 1000;   // approximate; will be overwritten by startTs from server
    document.getElementById('status-run-id').textContent = `run #${runId}`;

    // Fetch startTs from server immediately to sync relative times
    fetch(`/events/${runId}`).then(r => r.json()).then(d => {
      if (d.startTs) runStartTs = d.startTs;
    }).catch(() => {});

    startPolling(runId);
  }
  </script>

  </body>
  </html>
  ```

- [ ] **Step 2: Verify devui.html is syntactically valid HTML (quick sanity check)**

  ```bash
  .venv/bin/python -c "
  from pathlib import Path
  html = Path('devui.html').read_text()
  assert '<!DOCTYPE html>' in html
  assert 'startRun' in html
  assert 'swimlane-body' in html
  assert 'summary-panel' in html
  print('devui.html looks OK')
  "
  ```

  Expected: `devui.html looks OK`

- [ ] **Step 3: Commit**

  ```bash
  git add devui.html
  git commit -m "feat: add devui.html with form, status bar, swimlane, summary"
  ```

---

## Task 5: Wire up devui.py — complete the file

**Files:** Modify: `devui.py` (consolidate all code into final form)

At this point `devui.py` may have the code added piecemeal. This task verifies it forms a single coherent module.

- [ ] **Step 1: Confirm devui.py has all sections**

  ```bash
  .venv/bin/python -c "
  import ast, sys
  with open('devui.py') as f:
      src = f.read()
  ast.parse(src)          # syntax check
  assert 'RunEntry' in src
  assert 'CapturingApi' in src
  assert 'run_store' in src
  assert '_run_worker' in src
  assert 'post_run' in src
  assert 'get_events' in src
  assert 'get_index' in src
  assert 'Starlette' in src
  print('devui.py structure OK')
  "
  ```

  Expected: `devui.py structure OK`

  If any assertion fails, add the missing section from Task 3 Step 1.

- [ ] **Step 2: Run full test suite**

  ```bash
  .venv/bin/pytest tests/ -v
  ```

  Expected: all tests pass (existing tests + 7 devui tests).

- [ ] **Step 3: Commit (if any fixes were needed)**

  ```bash
  git add devui.py
  git commit -m "feat: finalize devui.py — all sections present"
  ```

---

## Task 6: Smoke test — manual end-to-end

**Files:** None created. This is a verification step.

- [ ] **Step 1: Start the dev UI server**

  In a terminal tab:
  ```bash
  AGENTAPI_BASE_URL=http://your-api-host .venv/bin/python devui.py
  ```

  Expected output:
  ```
  INFO:     Started server process [...]
  INFO:     Waiting for application startup.
  INFO:     Application startup complete.
  INFO:     Uvicorn running on http://127.0.0.1:3001
  ```

- [ ] **Step 2: Open browser to http://127.0.0.1:3001**

  Expected: dark-themed page with form, no swimlane visible yet.

- [ ] **Step 3: Fill form and click Run**

  - Company ID: `10`
  - Start Date: `2026-05-15`
  - End Date: `2026-05-26`
  - Click **▶ Run**

  Expected sequence:
  1. Status bar appears: "Starting run…"
  2. Swimlane headers appear
  3. Within ~1s: first event card appears in Supervisor column with tool name
  4. Events animate in over time — Unbilled, Batcher, Scrubber columns fill in
  5. Active column pulses while each agent runs
  6. Status bar updates to show current step
  7. Summary panel appears at bottom when complete
  8. Run button re-enables

- [ ] **Step 4: Verify data callouts are real**

  In the Unbilled column: event card shows the actual line count (e.g., `42 lines · truncated: false`).
  In the Batcher column: shows actual batch count and any failures.
  In the Summary panel: stat tiles show real numbers, severity badge matches what was submitted.

- [ ] **Step 5: Test error path (optional)**

  Stop the backend API, click Run again. Expected: status bar shows "Failed: …" in red, summary panel shows error message.

- [ ] **Step 6: Commit final state**

  ```bash
  git add -A
  git commit -m "feat: biller dev UI complete — devui.py + devui.html"
  ```

---

## Self-Review

**Spec coverage check:**

| Spec requirement | Covered by |
|---|---|
| Form: companyId, startDate, endDate, Run button | Task 4 |
| POST /run → starts run in background thread | Task 3 |
| CapturingApi intercepts append_action locally | Task 2 |
| GET /events/{run_id} returns events + status | Task 3 |
| Browser polls every 500ms | Task 4 (JS `startPolling`) |
| Swimlane: 4 columns mapped to actor field | Task 4 |
| Data callouts from output field (lines, batches, errors, severity) | Task 4 (`extractCallout`) |
| Active column pulse animation | Task 4 (`cell-active` CSS + `clearActiveColumns`) |
| Summary panel: 4 stat tiles + severity badge + summary text | Task 4 |
| T+ relative timestamps from `start_ts` | Task 2 (`RunEntry.start_ts`), Task 4 (`formatRelTime`) |
| Error handling: failed run shows error in UI | Task 4 (`showSummary` failed branch) |
| Zero new dependencies | Starlette + uvicorn already installed |
| `.superpowers/` in `.gitignore` | Task 1 |
| `python devui.py` to start | Task 3 (`__main__` block) |

**No placeholders found.**

**Type consistency:** `RunEntry`, `CapturingApi`, `run_store` defined in Task 2; referenced by name consistently in Task 3. `actorClass()`, `extractCallout()`, `renderEvent()`, `showSummary()` defined once and called consistently in Task 4. No naming drift.

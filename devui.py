"""
Biller Agent Dev UI
===================
Start: python devui.py
Open:  http://localhost:3001
Requires: AGENTAPI_BASE_URL env var (and optionally BILLER_AGENT_CODE, BILLER_MODEL_ID, AWS_REGION)
"""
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

log = logging.getLogger("devui")

# ── RunEntry ──────────────────────────────────────────────────────────────────

@dataclass
class RunEntry:
    events: list[dict] = field(default_factory=list)
    status: str = "running"          # running | complete | failed
    summary: str | None = None
    token_usage: dict | None = None
    error: str | None = None
    start_ts: float = field(default_factory=time.time)


# ── CapturingApi ──────────────────────────────────────────────────────────────

class CapturingApi:
    """Wraps HttpBillingApi: captures every append_action locally, forwards best-effort."""

    def __init__(self, real: Any, store: dict[int, RunEntry], run_id: int) -> None:
        self._real = real
        self._store = store
        self._run_id = run_id      # referenced in _run_worker (added in Task 3)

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
        summary, token_usage = run_billing(
            capturing, run_id, start_date, end_date, model_id, region, company_id
        )
        capturing.close_run(run_id, status="NeedsReview", summary=summary)
        run_store[run_id].status = "complete"
        run_store[run_id].summary = summary
        run_store[run_id].token_usage = token_usage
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
    return FileResponse(
        Path(__file__).parent / "devui.html",
        headers={"Cache-Control": "no-store, must-revalidate"},
    )


async def post_run(request: Request) -> JSONResponse:
    try:
        body = await request.json()
        company_id = int(body["companyId"])
        start_date = str(body["startDate"])
        end_date   = str(body["endDate"])
    except (KeyError, ValueError, TypeError) as exc:
        return JSONResponse({"error": f"Bad request: {exc}"}, status_code=400)

    try:
        cfg = BillerConfig.from_env()
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)

    real_api = HttpBillingApi(base_url=cfg.api_base_url, company_id=company_id)
    try:
        run_meta = real_api.open_run(
            agent_code=cfg.agent_code,
            trigger_type="ad_hoc",
            metadata={"startDate": start_date, "endDate": end_date},
        )
    except Exception as exc:
        log.exception("open_run failed")
        return JSONResponse({"error": str(exc)}, status_code=502)

    run_id = int(run_meta["runId"])
    run_store[run_id] = RunEntry()
    capturing = CapturingApi(real_api, run_store, run_id=run_id)

    loop = asyncio.get_running_loop()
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
        "status":     entry.status,
        "events":     list(entry.events),   # snapshot to avoid concurrent mutation
        "summary":    entry.summary,
        "tokenUsage": entry.token_usage,
        "error":      entry.error,
        "startTs":    entry.start_ts,
    })


# ── app ───────────────────────────────────────────────────────────────────────

async def get_debug(request: Request) -> JSONResponse:
    """Return raw events for a run — useful for diagnosing parser mismatches."""
    run_id = int(request.path_params["run_id"])
    entry = run_store.get(run_id)
    if entry is None:
        return JSONResponse({"error": "Run not found"}, status_code=404)
    scrub_evs = [e for e in entry.events if e.get("toolName") in
                 ("scrub_tool", "scrubber_subagent")]
    return JSONResponse({"scrub_events": scrub_evs})


app = Starlette(routes=[
    Route("/", get_index),
    Route("/run", post_run, methods=["POST"]),
    Route("/events/{run_id:int}", get_events),
    Route("/debug/{run_id:int}", get_debug),
])

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    uvicorn.run(app, host="127.0.0.1", port=3001, log_level="info")

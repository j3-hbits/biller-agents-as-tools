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

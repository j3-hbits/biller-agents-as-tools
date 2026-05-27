import time
from unittest.mock import MagicMock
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
    args, kwargs = real.append_action.call_args
    assert args == (3, 5, "tool_call")   # run_id, sequence, action_type forwarded correctly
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

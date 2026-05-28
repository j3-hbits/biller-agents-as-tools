from __future__ import annotations
import json
import logging
import time
from typing import Any
from strands.hooks import (
    HookProvider, HookRegistry,
    BeforeToolCallEvent, AfterToolCallEvent,
)
from .api_client import BillingApi

log = logging.getLogger(__name__)

class AuditState:
    """Shared across all per-agent hooks in one run. Single-threaded assumption:
    runs execute sequentially, so a list stack captures call nesting. If subagents
    are ever parallelized, replace _parent_stack with contextvars."""
    def __init__(self):
        self._seq = 0
        self._parent_stack: list[int] = []
        self._start_times: dict[int, float] = {}  # sequence -> monotonic start

    def next_sequence(self) -> int:
        self._seq += 1
        return self._seq

    def current_parent(self) -> int | None:
        return self._parent_stack[-1] if self._parent_stack else None

    def push(self, sequence: int) -> None:
        self._parent_stack.append(sequence)

    def pop(self) -> None:
        if self._parent_stack:
            self._parent_stack.pop()

    def mark_start(self, sequence: int) -> None:
        self._start_times[sequence] = time.monotonic()

    def latency_ms(self, sequence: int) -> int | None:
        start = self._start_times.pop(sequence, None)
        return None if start is None else int((time.monotonic() - start) * 1000)


def _coerce(value: Any) -> Any:
    """Best-effort JSON-able representation for input/output logging."""
    try:
        json.dumps(value)
        return value
    except (TypeError, ValueError):
        return {"repr": str(value)}


class BillingAuditHook(HookProvider):
    def __init__(self, api: BillingApi, run_id: int, actor: str, state: AuditState):
        self._api = api
        self._run_id = run_id
        self._actor = actor
        self._state = state
        self._pending: dict[str, list[int]] = {}  # tool name -> stack of sequences (paired before/after)

    def register_hooks(self, registry: HookRegistry) -> None:
        registry.add_callback(BeforeToolCallEvent, self.before_tool)
        registry.add_callback(AfterToolCallEvent, self.after_tool)

    def before_tool(self, event: BeforeToolCallEvent) -> None:
        try:
            name = event.tool_use["name"]
        except (AttributeError, KeyError, TypeError) as exc:
            log.error("audit before_tool: cannot read event.tool_use: %s | event=%r", exc, event)
            return
        seq = self._state.next_sequence()
        self._pending.setdefault(name, []).append(seq)
        self._state.mark_start(seq)
        self._state.push(seq)

    def after_tool(self, event: AfterToolCallEvent) -> None:
        try:
            name = event.tool_use["name"]
        except (AttributeError, KeyError, TypeError) as exc:
            log.error("audit after_tool: cannot read event.tool_use: %s | event=%r", exc, event)
            return
        stack = self._pending.get(name)
        seq = stack.pop() if stack else self._state.next_sequence()
        self._state.pop()
        parent = self._state.current_parent()
        status = "error" if event.exception is not None else "success"
        try:
            self._api.append_action(
                run_id=self._run_id, sequence=seq, action_type="tool_call",
                actor=self._actor, parent_sequence=parent, tool_name=name,
                input=_coerce(event.tool_use.get("input")),
                output=None if event.exception else _coerce(getattr(event, "result", None)),
                status=status,
                error_message=str(event.exception) if event.exception else None,
                model_step_latency_ms=self._state.latency_ms(seq))
        except Exception as exc:
            log.error("audit after_tool: append_action failed: %s", exc, exc_info=True)

    def log_decision(self, rationale: str, input: Any = None) -> None:
        seq = self._state.next_sequence()
        try:
            self._api.append_action(
                run_id=self._run_id, sequence=seq, action_type="decision",
                actor=self._actor, parent_sequence=self._state.current_parent(),
                decision_rationale=rationale, input=_coerce(input), status="success")
        except Exception as exc:
            log.error("audit log_decision: append_action failed: %s", exc, exc_info=True)

from __future__ import annotations
import re
import json
from strands import Agent, tool
from strands.models import BedrockModel
from .api_client import BillingApi
from .audit import AuditState, BillingAuditHook
from .ledger import RunLedger
from . import subagent_ops as ops

def _strip_thinking(text: str) -> str:
    """Remove <thinking>…</thinking> blocks that some models emit."""
    return re.sub(r"<thinking>.*?</thinking>", "", text, flags=re.DOTALL).strip()

def _add_usage(ledger: RunLedger, actor: str, agent_result: object) -> None:
    """Store per-actor token usage from an AgentResult into the run ledger.
    Silently swallows errors so metrics never break a run."""
    try:
        u = agent_result.metrics.accumulated_usage  # type: ignore[attr-defined]
        ledger.token_usage[actor] = {
            "inputTokens":  u.get("inputTokens",  0),
            "outputTokens": u.get("outputTokens", 0),
            "totalTokens":  u.get("totalTokens",  0),
        }
    except Exception:
        pass

SUPERVISOR_PROMPT = """You are the biller supervisor. Goal: produce draft invoice
batches for a date range and surface them for human review. Call these tools in order:
1. unbilled_subagent — fetch unbilled services for the date range.
2. batcher_subagent — create one draft batch per company.
3. scrubber_subagent — check each created batch for scrubbing errors.
4. submit_for_review — escalate with a concise reason: batches created, failed
   insurer groups, and scrubbing-error counts.
If unbilled_subagent reports truncation, do NOT call batcher_subagent — go straight
to submit_for_review explaining the result set was too large. Never post or send
claims; humans do that."""

def build_supervisor(api: BillingApi, run_id: int, model_id: str, region: str,
                     start_date: str, end_date: str, ledger: RunLedger):
    state = AuditState()
    model = BedrockModel(model_id=model_id, region_name=region, temperature=0.2)

    def sub(actor: str, prompt: str, tools: list) -> Agent:
        return Agent(model=model, callback_handler=None, system_prompt=prompt,
                     tools=tools, hooks=[BillingAuditHook(api, run_id, actor, state)])

    # ---- subagent billing tools (logged under each subagent's actor) ----
    @tool
    def fetch_unbilled_tool(query: str) -> str:
        """Fetch unbilled services for the run date range; flags truncation."""
        rows = ops.fetch_unbilled(api, run_id, start_date, end_date, ledger)
        return f"Fetched {len(rows)} unbilled lines (truncated={ledger.truncated})."

    @tool
    def create_batches_tool(query: str) -> str:
        """Group the fetched unbilled lines by insurer; create one draft batch each."""
        ops.create_batches(api, run_id, ledger, start_date, end_date)
        return (f"Created {len(ledger.created_batch_ids)} batch(es); "
                f"{len(ledger.failed_groups)} failed; "
                f"{ledger.ungroupable_count} ungroupable.")

    _MAX_ERROR_ROWS = 25  # cap per batch to avoid token bloat

    @tool
    def scrub_tool(query: str) -> str:
        """Check each created batch for scrubbing errors; return per-batch breakdown with error details."""
        reports = ops.scrub_batches(api, run_id, ledger.created_batch_ids, ledger)
        lines = [f"Scrubbing complete — {len(ledger.created_batch_ids)} batch(es) checked."]
        for r in reports:
            bid = r.get("batchId", "?")
            total = int(r.get("totalErrors") or 0)
            by_cat = r.get("byCategory") or {}
            # API may return individual rows under "errors" or "rows"
            error_rows = r.get("errors") or r.get("rows") or []
            if total == 0:
                lines.append(f"Batch #{bid}: clean")
            else:
                cats = ", ".join(f"{k}: {v}" for k, v in by_cat.items())
                lines.append(f"Batch #{bid}: {total} error(s) — categories: {cats}")
                if error_rows:
                    sample = error_rows[:_MAX_ERROR_ROWS]
                    lines.append(f"  Error details (first {len(sample)} of {total}):")
                    for e in sample:
                        lines.append(f"  {json.dumps(e, default=str)}")
        skipped = len(ledger.created_batch_ids) - len(reports)
        if skipped:
            lines.append(f"({skipped} batch(es) skipped — API error fetching scrub results)")
        lines.append(f"Total errors across all batches: {ledger.total_scrub_errors}.")
        return "\n".join(lines)

    unbilled_agent = sub("unbilled_subagent",
                         "Fetch unbilled services using your tool, then report the "
                         "count and whether the data was truncated.", [fetch_unbilled_tool])
    batcher_agent = sub("batcher_subagent",
                        "Create one draft invoice batch per insurer using your tool, "
                        "then report how many succeeded/failed.", [create_batches_tool])
    scrubber_agent = sub("scrubber_subagent",
                         "Check the created batches for scrubbing errors using your tool. "
                         "You will receive individual error rows — read their codes and messages "
                         "to understand what data is actually wrong or missing. "
                         "Then write a short plain-text summary (no markdown, no headers, no bullets): "
                         "one line per batch describing the dominant issues in plain language "
                         "(e.g. 'most patient IDs are missing', 'contract references not found'), "
                         "followed by one line stating the single most critical fix. "
                         "Do not just repeat counts — explain what is wrong.",
                         [scrub_tool])

    # ---- supervisor tools: the subagents, wrapped ----
    @tool
    def unbilled_subagent(query: str) -> str:
        """Fetch unbilled services for the run's date range. Reports truncation."""
        agent_result = unbilled_agent(query)
        _add_usage(ledger, "unbilled_subagent", agent_result)
        return str(agent_result)

    @tool
    def batcher_subagent(query: str) -> str:
        """Group unbilled services by insurer and create one draft batch each."""
        agent_result = batcher_agent(query)
        _add_usage(ledger, "batcher_subagent", agent_result)
        return str(agent_result)

    @tool
    def scrubber_subagent(query: str) -> str:
        """Check each created batch for scrubbing errors and tally them."""
        agent_result = scrubber_agent(query)
        _add_usage(ledger, "scrubber_subagent", agent_result)
        result = _strip_thinking(str(agent_result))
        ledger.scrub_reasoning = result
        return result

    @tool
    def submit_for_review(reason: str, severity: str = "medium") -> str:
        """Escalate the finished drafts to a human (severity: low|medium|high)."""
        api.human_review(run_id=run_id, reason=reason, severity=severity,
                         reference_type="BillingBatch",
                         reference_id=",".join(str(b) for b in ledger.created_batch_ids) or None,
                         context={"createdBatchIds": ledger.created_batch_ids})
        ledger.review_submitted = True
        return "Review submitted."

    return Agent(model=model, callback_handler=None,
                 hooks=[BillingAuditHook(api, run_id, "supervisor", state)],
                 system_prompt=SUPERVISOR_PROMPT,
                 tools=[unbilled_subagent, batcher_subagent, scrubber_subagent,
                        submit_for_review])

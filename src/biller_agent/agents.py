from __future__ import annotations
from strands import Agent, tool
from strands.models import BedrockModel
from .api_client import BillingApi
from .audit import AuditState, BillingAuditHook
from .ledger import RunLedger
from . import subagent_ops as ops

SUPERVISOR_PROMPT = """You are the biller supervisor. Goal: produce draft invoice
batches for a date range and surface them for human review. Call these tools in order:
1. unbilled_subagent — fetch unbilled services for the date range.
2. batcher_subagent — create one draft batch per insurer.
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

    @tool
    def scrub_tool(query: str) -> str:
        """Check each created batch for scrubbing errors and tally them."""
        ops.scrub_batches(api, run_id, ledger.created_batch_ids, ledger)
        return f"Total scrubbing errors: {ledger.total_scrub_errors}."

    unbilled_agent = sub("unbilled_subagent",
                         "Fetch unbilled services using your tool, then report the "
                         "count and whether the data was truncated.", [fetch_unbilled_tool])
    batcher_agent = sub("batcher_subagent",
                        "Create one draft invoice batch per insurer using your tool, "
                        "then report how many succeeded/failed.", [create_batches_tool])
    scrubber_agent = sub("scrubber_subagent",
                         "Check the created batches for scrubbing errors using your "
                         "tool, then report the totals.", [scrub_tool])

    # ---- supervisor tools: the subagents, wrapped ----
    @tool
    def unbilled_subagent(query: str) -> str:
        """Fetch unbilled services for the run's date range. Reports truncation."""
        return str(unbilled_agent(query))

    @tool
    def batcher_subagent(query: str) -> str:
        """Group unbilled services by insurer and create one draft batch each."""
        return str(batcher_agent(query))

    @tool
    def scrubber_subagent(query: str) -> str:
        """Check each created batch for scrubbing errors and tally them."""
        return str(scrubber_agent(query))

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

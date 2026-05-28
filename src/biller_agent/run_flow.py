from __future__ import annotations
from .api_client import BillingApi
from .ledger import RunLedger
from . import logger as L

def choose_severity(ledger: RunLedger) -> str:
    if ledger.truncated or ledger.failed_groups:
        return "high"
    if ledger.total_scrub_errors > 0 or ledger.ungroupable_count > 0:
        return "medium"
    return "low"

def build_summary(ledger: RunLedger) -> str:
    agents = ledger.token_usage.values()
    total_in  = sum(a.get("inputTokens",  0) for a in agents)
    total_out = sum(a.get("outputTokens", 0) for a in agents)
    total     = sum(a.get("totalTokens",  0) for a in agents)
    token_line = f"tokens used: {total} ({total_in} in / {total_out} out)"
    base = (f"Created {len(ledger.created_batch_ids)} draft batch(es); "
            f"{len(ledger.failed_groups)} insurer group(s) failed; "
            f"{ledger.total_scrub_errors} scrubbing error(s); "
            f"{ledger.ungroupable_count} ungroupable line(s). "
            f"Batch IDs: {ledger.created_batch_ids}. {token_line}.")
    if ledger.scrub_reasoning:
        base += f"\n\nScrubber analysis:\n{ledger.scrub_reasoning}"
    return base

def ensure_human_review(api: BillingApi, run_id: int, ledger: RunLedger) -> None:
    """Fallback so a run never ends without a review, even if the LLM skipped it."""
    if ledger.review_submitted:
        return
    severity = choose_severity(ledger)
    api.human_review(
        run_id=run_id, reason=build_summary(ledger),
        severity=severity,
        reference_type="BillingBatch",
        reference_id=",".join(str(b) for b in ledger.created_batch_ids) or None,
        context={"createdBatchIds": ledger.created_batch_ids,
                 "failedGroups": ledger.failed_groups,
                 "scrubErrors": ledger.total_scrub_errors})
    ledger.review_submitted = True
    L.log_review_submitted(severity, ledger.created_batch_ids)

def run_billing(api: BillingApi, run_id: int, start_date: str, end_date: str,
                model_id: str, region: str, company_id: int = 0) -> str:
    from .agents import build_supervisor
    L.log_run_start(run_id, company_id, start_date, end_date)
    ledger = RunLedger()
    supervisor = build_supervisor(api, run_id, model_id, region,
                                  start_date, end_date, ledger)
    sup_result = supervisor(f"Create draft invoice batches for {start_date} to {end_date} "
                            "and submit them for review.")
    try:
        u = sup_result.metrics.accumulated_usage
        ledger.token_usage["supervisor"] = {
            "inputTokens":  u.get("inputTokens",  0),
            "outputTokens": u.get("outputTokens", 0),
            "totalTokens":  u.get("totalTokens",  0),
        }
    except Exception:
        pass
    ensure_human_review(api, run_id, ledger)
    summary = build_summary(ledger)
    L.log_run_end(run_id, summary)
    return summary, ledger.token_usage

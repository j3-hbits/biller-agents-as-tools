from __future__ import annotations
from .api_client import BillingApi
from .ledger import RunLedger

def choose_severity(ledger: RunLedger) -> str:
    if ledger.truncated or ledger.failed_groups:
        return "high"
    if ledger.total_scrub_errors > 0 or ledger.ungroupable_count > 0:
        return "medium"
    return "low"

def build_summary(ledger: RunLedger) -> str:
    return (f"Created {len(ledger.created_batch_ids)} draft batch(es); "
            f"{len(ledger.failed_groups)} insurer group(s) failed; "
            f"{ledger.total_scrub_errors} scrubbing error(s); "
            f"{ledger.ungroupable_count} ungroupable line(s). "
            f"Batch IDs: {ledger.created_batch_ids}.")

def ensure_human_review(api: BillingApi, run_id: int, ledger: RunLedger) -> None:
    """Fallback so a run never ends without a review, even if the LLM skipped it."""
    if ledger.review_submitted:
        return
    api.human_review(
        run_id=run_id, reason=build_summary(ledger),
        severity=choose_severity(ledger),
        reference_type="BillingBatch",
        reference_id=",".join(str(b) for b in ledger.created_batch_ids) or None,
        context={"createdBatchIds": ledger.created_batch_ids,
                 "failedGroups": ledger.failed_groups,
                 "scrubErrors": ledger.total_scrub_errors})
    ledger.review_submitted = True

def run_billing(api: BillingApi, run_id: int, start_date: str, end_date: str,
                model_id: str, region: str) -> str:
    from .agents import build_supervisor          # local import avoids importing strands at module load
    ledger = RunLedger()
    supervisor = build_supervisor(api, run_id, model_id, region,
                                  start_date, end_date, ledger)
    supervisor(f"Create draft invoice batches for {start_date} to {end_date} "
               "and submit them for review.")
    ensure_human_review(api, run_id, ledger)      # fallback if LLM skipped it
    return build_summary(ledger)

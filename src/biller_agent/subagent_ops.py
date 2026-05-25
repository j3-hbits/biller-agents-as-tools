from __future__ import annotations
from decimal import Decimal
from .api_client import BillingApi
from .grouping import UnbilledLine, group_by_insurer
from .ledger import RunLedger

class TruncatedError(Exception):
    """Raised when unbilled results are truncated (spec §8 hard stop)."""

def _to_lines(rows: list[dict]) -> list[UnbilledLine]:
    return [UnbilledLine(
        patient_id=r["patientId"], patient_name=r.get("patientName", ""),
        customer_id=r["customerId"], customer_name=r.get("customerName", ""),
        insurance_profile_id=r.get("insuranceProfileId") or 0,
        amount=Decimal(str(r.get("amount") or 0))) for r in rows]

def fetch_unbilled(api: BillingApi, run_id: int, start_date: str, end_date: str,
                   ledger: RunLedger, **filters) -> list[dict]:
    resp = api.get_unbilled_services(run_id, start_date, end_date, **filters)
    ledger.unbilled_rows = resp.get("rows", [])
    if resp.get("truncated"):
        ledger.truncated = True               # deterministic backstop (spec §8)
        raise TruncatedError(
            f"Unbilled results truncated ({resp.get('rowCount')} of more); "
            "narrow the date range or escalate.")
    return ledger.unbilled_rows

def create_batches(api: BillingApi, run_id: int, ledger: RunLedger,
                   start_date: str, end_date: str) -> list[dict]:
    if ledger.truncated:                       # never bill a partial result set
        return []
    result = group_by_insurer(_to_lines(ledger.unbilled_rows))
    ledger.ungroupable_count = len(result.ungroupable)
    batches: list[dict] = []
    for group in result.groups:
        payload = {
            "startDate": start_date, "endDate": end_date, "batchId": 0,
            "batchDescription": f"Auto {start_date}..{end_date} insurer "
                                f"{group.insurance_profile_id}",
            "patients": [{
                "patientId": p.patient_id, "customerId": p.customer_id,
                "customerName": p.customer_name,
                "insuranceProfileId": p.insurance_profile_id,
            } for p in group.patients],
        }
        resp = api.create_invoices(run_id, payload)
        entry = {**resp, "insuranceProfileId": group.insurance_profile_id}
        batches.append(entry)
        if resp.get("success") and resp.get("batchId"):
            ledger.created_batch_ids.append(resp["batchId"])
        else:                                    # one bad group never aborts the run
            ledger.failed_groups.append(entry)
    return batches

def scrub_batches(api: BillingApi, run_id: int, batch_ids: list[int],
                  ledger: RunLedger) -> list[dict]:
    reports = []
    for bid in batch_ids:
        resp = api.get_scrubbing_errors(run_id, bid)
        ledger.total_scrub_errors += int(resp.get("totalErrors") or 0)
        reports.append(resp)
    return reports

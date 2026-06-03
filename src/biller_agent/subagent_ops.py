from __future__ import annotations
import json


import logging
from decimal import Decimal
from .api_client import BillingApi
from .grouping import UnbilledLine, group_into_batches
from .ledger import RunLedger
from . import logger as L

_log = logging.getLogger("biller")

class TruncatedError(Exception):
    """Raised when unbilled results are truncated (spec §8 hard stop)."""

def _to_lines(rows: list[dict]) -> list[UnbilledLine]:
    return [UnbilledLine(
        patient_id=r["patientId"], patient_name=r.get("patientName") or "",
        customer_id=r["customerId"], customer_name=r.get("customerName") or "",
        insurance_profile_id=r.get("insuranceProfileId") or 0,
        amount=Decimal(str(r.get("amount") or 0))) for r in rows]

def fetch_unbilled(api: BillingApi, run_id: int, start_date: str, end_date: str,
                   ledger: RunLedger, **filters) -> list[dict]:
    resp = api.get_unbilled_services(run_id, start_date, end_date, **filters)
    print('--------------JATIN- GET UNBILLED')
    print(json.dumps(resp, indent=4))
    ledger.unbilled_rows = resp.get("rows", [])
    ledger.truncated = bool(resp.get("truncated"))
    L.log_unbilled_fetched(ledger.unbilled_rows, ledger.truncated)
    if ledger.truncated:
        raise TruncatedError(
            f"Unbilled results truncated ({resp.get('rowCount')} of more); "
            "narrow the date range or escalate.")
    return ledger.unbilled_rows

def create_batches(api: BillingApi, run_id: int, ledger: RunLedger,
                   start_date: str, end_date: str) -> list[dict]:
    if ledger.truncated:                       # never bill a partial result set
        return []
    result = group_into_batches(_to_lines(ledger.unbilled_rows))
    ledger.ungroupable_count = len(result.ungroupable)
    L.log_grouping(len(result.groups), ledger.ungroupable_count)
    batches: list[dict] = []
    for group in result.groups:
        description = ("Multiple Funding Sources" if group.has_multiple_funding_sources
                       else group.patients[0].customer_name)
        payload = {
            "startDate": start_date, "endDate": end_date, "batchId": 0,
            "batchDescription": description,
            "patients": [{
                "patientId": p.patient_id, "customerId": p.customer_id,
                "customerName": p.customer_name,
                "insuranceProfileId": p.insurance_profile_id,
            } for p in group.patients],
        }
        #print payload here
        print('---------------JATIN')
        #this printing is truncating the json, can yoy pretty print?
        print(json.dumps(payload, indent=4))
        resp = api.create_invoices(run_id, payload)
        batches.append(resp)
        if resp.get("success") and resp.get("batchId"):
            ledger.created_batch_ids.append(resp["batchId"])
            L.log_batch_created(resp["batchId"], len(group.patients), group.has_multiple_funding_sources)
        else:
            ledger.failed_groups.append(resp)
            L.log_batch_failed(description, resp.get("error"))
    return batches

def scrub_batches(api: BillingApi, run_id: int, batch_ids: list[int],
                  ledger: RunLedger) -> list[dict]:
    L.log_scrub_start(batch_ids)
    reports = []
    for bid in batch_ids:
        try:
            resp = api.get_scrubbing_errors(run_id, bid)
            errors = int(resp.get("totalErrors") or 0)
            ledger.total_scrub_errors += errors
            ledger.scrub_reports.append(resp)
            L.log_scrub_result(bid, errors)
            reports.append(resp)
        except Exception as exc:
            _log.warning("[SCRUBBER              ] batch #%d → API error: %s", bid, exc)
    return reports

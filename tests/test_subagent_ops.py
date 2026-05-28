import pytest
from biller_agent.ledger import RunLedger
from biller_agent.subagent_ops import (
    fetch_unbilled, create_batches, scrub_batches, TruncatedError,
)

class FakeApi:
    def __init__(self, unbilled=None, create_results=None, scrub=None):
        self._unbilled = unbilled or {"rows": [], "rowCount": 0, "truncated": False}
        self._create_results = create_results or {}  # keyed by customer_id
        self._scrub = scrub or {}
        self.created_payloads = []
    def get_unbilled_services(self, run_id, start_date, end_date, **f):
        return self._unbilled
    def create_invoices(self, run_id, payload):
        self.created_payloads.append(payload)
        cid = payload["patients"][0]["customerId"]
        return self._create_results.get(cid, self._create_results.get(1,
               {"success": True, "batchId": 9000, "invoiceIds": []}))
    def get_scrubbing_errors(self, run_id, batch_id, max_rows=500):
        return self._scrub[batch_id]

def _row(pid, ipid, amount, cust=1, cname="Acme"):
    return {"patientId": pid, "patientName": f"P{pid}", "customerId": cust,
            "customerName": cname, "insuranceProfileId": ipid, "amount": amount}

def test_fetch_unbilled_raises_and_flags_on_truncation():
    api = FakeApi(unbilled={"rows": [_row(1, 500, 9)], "rowCount": 1, "truncated": True})
    ledger = RunLedger()
    with pytest.raises(TruncatedError):
        fetch_unbilled(api, run_id=1, start_date="2026-05-01", end_date="2026-05-31",
                       ledger=ledger)
    assert ledger.truncated is True

def test_fetch_unbilled_stores_rows_in_ledger():
    api = FakeApi(unbilled={"rows": [_row(1, 500, 9)], "rowCount": 1, "truncated": False})
    ledger = RunLedger()
    rows = fetch_unbilled(api, run_id=1, start_date="2026-05-01", end_date="2026-05-31",
                          ledger=ledger)
    assert len(rows) == 1
    assert ledger.unbilled_rows == rows

def test_create_batches_one_batch_for_all_patients():
    """All patients regardless of customer or insurer → one batch call."""
    api = FakeApi(create_results={
        1: {"success": True, "batchId": 8001, "invoiceIds": [1, 2]},
    })
    ledger = RunLedger()
    ledger.unbilled_rows = [_row(1, 500, 10), _row(2, 777, 20),
                            _row(3, 500, 5, cust=99, cname="Other")]

    batches = create_batches(api, run_id=1, ledger=ledger,
                             start_date="2026-05-01", end_date="2026-05-31")

    assert len(api.created_payloads) == 1
    payload = api.created_payloads[0]
    assert payload["batchDescription"] == "Multiple Funding Sources"
    assert {p["patientId"] for p in payload["patients"]} == {1, 2, 3}
    assert ledger.created_batch_ids == [8001]

def test_create_batches_failure_recorded():
    api = FakeApi(create_results={
        1: {"success": False, "batchId": None, "error": "missing provider NPI"},
    })
    ledger = RunLedger()
    ledger.unbilled_rows = [_row(1, 500, 10), _row(2, 777, 20)]

    create_batches(api, run_id=1, ledger=ledger,
                   start_date="2026-05-01", end_date="2026-05-31")

    assert ledger.created_batch_ids == []
    assert ledger.failed_groups[0]["error"] == "missing provider NPI"

def test_create_batches_refuses_when_truncated():
    api = FakeApi()
    ledger = RunLedger(); ledger.truncated = True
    batches = create_batches(api, run_id=1, ledger=ledger,
                             start_date="2026-05-01", end_date="2026-05-31")
    assert batches == []
    assert api.created_payloads == []

def test_scrub_batches_tallies_errors():
    api = FakeApi(scrub={8001: {"batchId": 8001, "totalErrors": 2,
                                "byCategory": {"Patient": 2}, "truncated": False}})
    ledger = RunLedger()
    reports = scrub_batches(api, run_id=1, batch_ids=[8001], ledger=ledger)
    assert reports[0]["totalErrors"] == 2
    assert ledger.total_scrub_errors == 2

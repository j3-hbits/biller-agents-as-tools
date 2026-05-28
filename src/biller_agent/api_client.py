from __future__ import annotations
from typing import Any, Protocol
import json
import logging
import httpx

_log = logging.getLogger("biller.api")

class BillingApi(Protocol):
    def open_run(self, agent_code: str, trigger_type: str,
                 metadata: dict | None = None) -> dict: ...
    def close_run(self, run_id: int, status: str,
                  summary: str | None = None, error_message: str | None = None) -> dict: ...
    def append_action(self, run_id: int, sequence: int, action_type: str, *,
                      actor: str, parent_sequence: int | None = None,
                      tool_name: str | None = None, input: Any = None, output: Any = None,
                      decision_rationale: str | None = None, status: str = "success",
                      error_message: str | None = None,
                      model_step_latency_ms: int | None = None) -> dict: ...
    def human_review(self, run_id: int, reason: str, severity: str,
                     reference_type: str | None = None, reference_id: str | None = None,
                     context: Any = None) -> dict: ...
    def get_unbilled_services(self, run_id: int, start_date: str, end_date: str,
                              **filters: Any) -> dict: ...
    def create_invoices(self, run_id: int, payload: dict) -> dict: ...
    def get_scrubbing_errors(self, run_id: int, batch_id: int, max_rows: int = 500) -> dict: ...
    def list_batches(self, run_id: int, batch_id: int | None = None) -> dict: ...


class HttpBillingApi:
    def __init__(self, base_url: str, company_id: int, _http: httpx.Client | None = None):
        self._company_id = company_id
        self._http = _http or httpx.Client(base_url=base_url, timeout=120.0)

    def _company_headers(self) -> dict:
        return {"X-Company-Id": str(self._company_id)}

    def _run_headers(self, run_id: int) -> dict:
        return {"X-Company-Id": str(self._company_id), "X-Agent-Run-Id": str(run_id)}

    def open_run(self, agent_code, trigger_type, metadata=None):
        r = self._http.post("/agent/runs", headers=self._company_headers(), json={
            "agentCode": agent_code, "triggerType": trigger_type,
            "triggerMetadata": metadata,
        })
        r.raise_for_status()
        return r.json()

    def close_run(self, run_id, status, summary=None, error_message=None):
        body: dict = {"status": status}
        if summary is not None:       body["summary"] = summary
        if error_message is not None: body["errorMessage"] = error_message
        r = self._http.patch(f"/agent/runs/{run_id}", headers=self._run_headers(run_id), json=body)
        r.raise_for_status()
        return r.json()

    def append_action(self, run_id, sequence, action_type, *, actor,
                      parent_sequence=None, tool_name=None, input=None, output=None,
                      decision_rationale=None, status="success",
                      error_message=None, model_step_latency_ms=None):
        body: dict = {
            "sequence": sequence, "actionType": action_type,
            "status": status, "actor": actor,
        }
        if tool_name is not None:          body["toolName"] = tool_name
        if input is not None:              body["input"] = input
        if output is not None:             body["output"] = output
        if decision_rationale is not None: body["decisionRationale"] = decision_rationale
        if model_step_latency_ms is not None: body["modelStepLatencyMs"] = model_step_latency_ms
        if error_message is not None:      body["errorMessage"] = error_message
        if parent_sequence is not None:    body["parentSequence"] = parent_sequence
        r = self._http.post("/agent/actions", headers=self._run_headers(run_id), json=body)
        r.raise_for_status()
        return r.json()

    def human_review(self, run_id, reason, severity, reference_type=None,
                     reference_id=None, context=None):
        body: dict = {"reason": reason, "severity": severity}
        if reference_type is not None: body["referenceType"] = reference_type
        if reference_id is not None:   body["referenceId"] = reference_id
        if context is not None:        body["context"] = context
        r = self._http.post("/agent/human-review", headers=self._run_headers(run_id), json=body)
        r.raise_for_status()
        return r.json()

    def get_unbilled_services(self, run_id, start_date, end_date, **filters):
        params = {"startDate": start_date, "endDate": end_date}
        params.update({k: v for k, v in filters.items() if v is not None})
        r = self._http.get("/tools/billing/unbilled-services",
                           headers=self._run_headers(run_id), params=params)
        r.raise_for_status()
        return r.json()

    def create_invoices(self, run_id, payload):
        _log.info("→ POST /tools/billing/create-invoices  body=%s", _compact(payload))
        r = self._http.post("/tools/billing/create-invoices",
                            headers=self._run_headers(run_id), json=payload)
        _log.info("← POST /tools/billing/create-invoices  status=%d  body=%s",
                  r.status_code, _compact(r.json() if r.content else {}))
        r.raise_for_status()
        return r.json()

    def get_scrubbing_errors(self, run_id, batch_id, max_rows=500):
        r = self._http.get(f"/tools/billing/batches/{batch_id}/scrubbing-errors",
                           headers=self._run_headers(run_id), params={"maxRows": max_rows})
        r.raise_for_status()
        return r.json()

    def list_batches(self, run_id, batch_id=None):
        path = "/tools/billing/batches" if batch_id is None \
            else f"/tools/billing/batches/{batch_id}"
        r = self._http.get(path, headers=self._run_headers(run_id))
        r.raise_for_status()
        return r.json()


def _compact(obj: Any, max_len: int = 400) -> str:
    s = json.dumps(obj, default=str, separators=(",", ":"))
    return s if len(s) <= max_len else s[:max_len] + "…"

import json
import httpx
from biller_agent.api_client import HttpBillingApi

def _client_with(handler):
    transport = httpx.MockTransport(handler)
    http = httpx.Client(transport=transport, base_url="http://test")
    return HttpBillingApi(base_url="http://test", company_id=58, _http=http)

def test_open_run_sends_company_header_only():
    seen = {}
    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["company"] = request.headers.get("X-Company-Id")
        seen["run"] = request.headers.get("X-Agent-Run-Id")
        return httpx.Response(201, json={"runId": 999, "userId": 48330, "status": "Started"})

    api = _client_with(handler)
    run = api.open_run(agent_code="BILLING", trigger_type="ad_hoc", metadata={"k": "v"})

    assert seen["path"] == "/agent/runs"
    assert seen["company"] == "58"
    assert seen["run"] is None          # open_run is runless
    assert run["runId"] == 999

def test_get_unbilled_services_sends_run_header_and_params():
    seen = {}
    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["run"] = request.headers.get("X-Agent-Run-Id")
        seen["start"] = request.url.params.get("startDate")
        return httpx.Response(200, json={"rows": [], "rowCount": 0, "truncated": False})

    api = _client_with(handler)
    resp = api.get_unbilled_services(run_id=999, start_date="2026-05-01", end_date="2026-05-31")

    assert seen["path"] == "/tools/billing/unbilled-services"
    assert seen["run"] == "999"
    assert seen["start"] == "2026-05-01"
    assert resp["truncated"] is False

def test_append_action_sends_actor_and_parent():
    body = {}
    def handler(request: httpx.Request) -> httpx.Response:
        body.update(json.loads(request.content))
        return httpx.Response(201, json={"actionId": 1, "sequence": body["sequence"]})

    api = _client_with(handler)
    api.append_action(run_id=999, sequence=2, action_type="tool_call",
                      actor="batcher_subagent", parent_sequence=1,
                      tool_name="create_invoices", status="success")

    assert body["actor"] == "batcher_subagent"
    assert body["parentSequence"] == 1
    assert body["toolName"] == "create_invoices"

def test_list_batches_routes_correctly():
    paths = []
    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(200, json={"batches": []})

    api = _client_with(handler)
    api.list_batches(run_id=999)
    api.list_batches(run_id=999, batch_id=8001)

    assert paths[0] == "/tools/billing/batches"
    assert paths[1] == "/tools/billing/batches/8001"

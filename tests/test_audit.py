from biller_agent.audit import AuditState, BillingAuditHook

class FakeApi:
    def __init__(self):
        self.actions = []
    def append_action(self, run_id, sequence, action_type, *, actor,
                      parent_sequence=None, tool_name=None, input=None, output=None,
                      decision_rationale=None, status="success",
                      error_message=None, model_step_latency_ms=None):
        self.actions.append(dict(sequence=sequence, actor=actor,
                                 parent_sequence=parent_sequence, tool_name=tool_name,
                                 status=status))
        return {"actionId": len(self.actions), "sequence": sequence}

class Evt:
    def __init__(self, name, exception=None):
        self.tool_use = {"name": name, "input": {}}
        self.exception = exception
        self.result = {"ok": True}

def test_nested_tool_calls_get_actor_and_parent():
    api = FakeApi()
    state = AuditState()
    sup = BillingAuditHook(api, run_id=1, actor="supervisor", state=state)
    sub = BillingAuditHook(api, run_id=1, actor="batcher_subagent", state=state)

    # supervisor calls subagent tool ...
    sup.before_tool(Evt("batcher_subagent"))
    #   ... which (nested) calls the billing tool
    sub.before_tool(Evt("create_invoices"))
    sub.after_tool(Evt("create_invoices"))
    sup.after_tool(Evt("batcher_subagent"))

    # inner call completes first, so insertion order is [2, 1]; assert by sequence value
    assert {a["sequence"] for a in api.actions} == {1, 2}
    outer = next(a for a in api.actions if a["tool_name"] == "batcher_subagent")
    inner = next(a for a in api.actions if a["tool_name"] == "create_invoices")
    assert outer["actor"] == "supervisor"
    assert outer["sequence"] == 1
    assert outer["parent_sequence"] is None
    assert inner["actor"] == "batcher_subagent"
    assert inner["sequence"] == 2
    assert inner["parent_sequence"] == outer["sequence"]   # nesting captured

def test_decision_logging_uses_counter():
    api = FakeApi()
    hook = BillingAuditHook(api, run_id=1, actor="supervisor", state=AuditState())
    hook.log_decision("grouping by insurer", input={"insurers": 3})
    assert api.actions[0]["status"] == "success"
    assert api.actions[0]["sequence"] == 1

def test_error_status_on_exception():
    api = FakeApi()
    hook = BillingAuditHook(api, run_id=1, actor="unbilled_subagent", state=AuditState())
    hook.before_tool(Evt("get_unbilled_services"))
    hook.after_tool(Evt("get_unbilled_services", exception=RuntimeError("boom")))
    assert api.actions[-1]["status"] == "error"

def test_same_tool_called_twice_logs_both():
    api = FakeApi()
    hook = BillingAuditHook(api, run_id=1, actor="supervisor", state=AuditState())
    hook.before_tool(Evt("fetch_data"))
    hook.after_tool(Evt("fetch_data"))
    hook.before_tool(Evt("fetch_data"))
    hook.after_tool(Evt("fetch_data"))
    assert len(api.actions) == 2
    assert {a["sequence"] for a in api.actions} == {1, 2}

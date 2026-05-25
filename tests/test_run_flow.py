from biller_agent.ledger import RunLedger
from biller_agent.run_flow import build_summary, ensure_human_review, choose_severity

class FakeApi:
    def __init__(self):
        self.reviews = []
    def human_review(self, run_id, reason, severity, reference_type=None,
                     reference_id=None, context=None):
        self.reviews.append(dict(reason=reason, severity=severity,
                                 reference_type=reference_type))
        return {"reviewId": len(self.reviews), "status": "open"}

def test_choose_severity_high_on_failure():
    led = RunLedger(); led.failed_groups = [{"insuranceProfileId": 1}]
    assert choose_severity(led) == "high"

def test_choose_severity_high_on_truncation():
    led = RunLedger(); led.truncated = True
    assert choose_severity(led) == "high"

def test_choose_severity_medium_on_errors():
    led = RunLedger(); led.total_scrub_errors = 3
    assert choose_severity(led) == "medium"

def test_choose_severity_low_when_clean():
    assert choose_severity(RunLedger()) == "low"

def test_ensure_human_review_posts_when_llm_forgot():
    api = FakeApi()
    led = RunLedger(); led.created_batch_ids = [8001]
    ensure_human_review(api, run_id=5, ledger=led)
    assert len(api.reviews) == 1
    assert api.reviews[0]["reference_type"] == "BillingBatch"

def test_ensure_human_review_skips_when_already_submitted():
    api = FakeApi()
    led = RunLedger(); led.review_submitted = True
    ensure_human_review(api, run_id=5, ledger=led)
    assert api.reviews == []

def test_build_summary_mentions_counts():
    led = RunLedger(); led.created_batch_ids = [1, 2]; led.total_scrub_errors = 4
    s = build_summary(led)
    assert "2" in s and "4" in s

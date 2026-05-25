import pytest
from biller_agent.config import BillerConfig

def test_from_env_reads_values(monkeypatch):
    monkeypatch.setenv("AGENTAPI_BASE_URL", "http://localhost:5050")
    monkeypatch.setenv("BILLER_AGENT_CODE", "BILLING")
    monkeypatch.setenv("BILLER_MODEL_ID", "anthropic.claude-sonnet-4-20250514-v1:0")
    monkeypatch.setenv("AWS_REGION", "us-west-2")

    cfg = BillerConfig.from_env()

    assert cfg.api_base_url == "http://localhost:5050"
    assert cfg.agent_code == "BILLING"
    assert cfg.model_id == "anthropic.claude-sonnet-4-20250514-v1:0"
    assert cfg.region == "us-west-2"

def test_from_env_requires_base_url(monkeypatch):
    monkeypatch.delenv("AGENTAPI_BASE_URL", raising=False)
    with pytest.raises(ValueError):
        BillerConfig.from_env()

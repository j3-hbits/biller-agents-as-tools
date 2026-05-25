from __future__ import annotations
import os
from dataclasses import dataclass

@dataclass(frozen=True)
class BillerConfig:
    api_base_url: str
    agent_code: str
    model_id: str
    region: str

    @staticmethod
    def from_env() -> "BillerConfig":
        base_url = os.environ.get("AGENTAPI_BASE_URL")
        if not base_url:
            raise ValueError("AGENTAPI_BASE_URL is required")
        return BillerConfig(
            api_base_url=base_url,
            agent_code=os.environ.get("BILLER_AGENT_CODE", "BILLING"),
            model_id=os.environ.get(
                "BILLER_MODEL_ID", "anthropic.claude-sonnet-4-20250514-v1:0"),
            region=os.environ.get("AWS_REGION", "us-west-2"),
        )

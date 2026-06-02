import logging
import os
import sys

# direct_code_deploy copies files to /var/task/ but doesn't install the local
# package, so add src/ explicitly so `biller_agent` is importable.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from biller_agent.config import BillerConfig
from biller_agent.api_client import HttpBillingApi
from biller_agent.run_flow import run_billing

app = BedrockAgentCoreApp()

@app.entrypoint
def invoke(payload):
    """Payload: {companyId, startDate (YYYY-MM-DD), endDate (YYYY-MM-DD)}."""
    cfg = BillerConfig.from_env()
    company_id = int(payload["companyId"])
    start_date = payload["startDate"]
    end_date = payload["endDate"]

    api = HttpBillingApi(base_url=cfg.api_base_url, company_id=company_id)
    run = api.open_run(agent_code=cfg.agent_code, trigger_type="ad_hoc",
                       metadata={"startDate": start_date, "endDate": end_date})
    run_id = run["runId"]
    try:
        summary = run_billing(api, run_id, start_date, end_date,
                              cfg.model_id, cfg.region, company_id)
        api.close_run(run_id, status="NeedsReview", summary=summary)
        return {"runId": run_id, "status": "NeedsReview", "summary": summary}
    except Exception as exc:
        api.close_run(run_id, status="Failed", error_message=str(exc))
        raise

if __name__ == "__main__":
    # log_level="info" overrides the framework default of "warning", which silences
    # all uvicorn startup messages and makes the tab appear dead after launch.
    app.run(log_level="info")

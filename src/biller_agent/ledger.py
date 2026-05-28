from __future__ import annotations
from dataclasses import dataclass, field

@dataclass
class RunLedger:
    """Mutable scratchpad shared across the run so run_billing can build a
    deterministic summary + fallback escalation regardless of LLM phrasing.
    Also carries the fetched unbilled rows between subagents (no double-fetch)."""
    unbilled_rows: list[dict] = field(default_factory=list)
    truncated: bool = False
    created_batch_ids: list[int] = field(default_factory=list)
    failed_groups: list[dict] = field(default_factory=list)
    ungroupable_count: int = 0
    total_scrub_errors: int = 0
    scrub_reasoning: str = ""
    scrub_reports: list[dict] = field(default_factory=list)  # full per-batch API responses
    token_usage: dict = field(default_factory=dict)  # actor → {inputTokens, outputTokens, totalTokens}
    review_submitted: bool = False

from __future__ import annotations
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(message)s",
    datefmt="%H:%M:%S",
)

def _log(actor: str, msg: str) -> None:
    logging.getLogger("biller").info("[%-22s] %s", actor, msg)

def log_run_start(run_id: int, company_id: int, start_date: str, end_date: str) -> None:
    _log("SUPERVISOR", f"run #{run_id} started | company={company_id} | {start_date} → {end_date}")

def log_run_end(run_id: int, summary: str) -> None:
    _log("SUPERVISOR", f"run #{run_id} complete | {summary}")

def log_unbilled_fetched(rows: list[dict], truncated: bool) -> None:
    ids = [r.get("patientId") for r in rows[:10]]
    suffix = f" ... (+{len(rows)-10} more)" if len(rows) > 10 else ""
    trunc = " [TRUNCATED]" if truncated else ""
    _log("UNBILLED CHECKER", f"fetched {len(rows)} unbilled line(s) | patient IDs: {ids}{suffix}{trunc}")

def log_grouping(n_groups: int, ungroupable: int) -> None:
    _log("BATCHER", f"grouped into {n_groups} insurer bucket(s) | {ungroupable} ungroupable line(s)")

def log_batch_created(batch_id: int, patient_count: int, has_multiple: bool) -> None:
    label = "Multiple Funding Sources" if has_multiple else "single funding source"
    _log("BATCHER", f"{label} → batch #{batch_id} created | {patient_count} patient(s)")

def log_batch_failed(description: str, error: str | None) -> None:
    _log("BATCHER", f"{description} → FAILED | {error or 'no detail'}")

def log_scrub_start(batch_ids: list[int]) -> None:
    _log("SCRUBBER", f"checking {len(batch_ids)} batch(es): {batch_ids}")

def log_scrub_result(batch_id: int, error_count: int) -> None:
    status = f"{error_count} error(s)" if error_count else "clean"
    _log("SCRUBBER", f"batch #{batch_id} → {status}")

def log_review_submitted(severity: str, batch_ids: list[int]) -> None:
    _log("SUPERVISOR", f"human review submitted | severity={severity} | batch IDs: {batch_ids}")

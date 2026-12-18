"""History Agent: risk context only. It never changes the claim status."""
from __future__ import annotations

from code.schemas.vocab import normalize_flags


def run(user_id: str, history_rows: list[dict]) -> dict:
    history = next((row for row in history_rows if row.get("user_id") == user_id), None)
    if history is None:
        return {"found": False, "risk_flags": [], "history_summary": "No claim history on file."}

    flags = [f for f in normalize_flags(history.get("history_flags")).split(";") if f != "none"]
    rejected = _int(history.get("rejected_claim"))
    recent = _int(history.get("last_90_days_claim_count"))
    past = _int(history.get("past_claim_count"))
    # Derived signal for users whose history has not been pre-flagged.
    if not flags and (rejected >= 3 or recent >= 5 or (past >= 4 and rejected / max(past, 1) >= 0.5)):
        flags.append("user_history_risk")
    if "user_history_risk" in flags and "manual_review_required" not in flags:
        flags.append("manual_review_required")
    return {
        "found": True,
        "risk_flags": flags,
        "history_summary": history.get("history_summary", ""),
        "stats": {"past": past, "rejected": rejected, "last_90_days": recent},
    }


def _int(value) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0

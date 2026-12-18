"""Claim Agent: extracts what the customer is actually claiming.

Two layers:
1. A deterministic, object-scoped keyword extractor (offline fallback / hint).
2. `merge_with_model`, which prefers the vision-LLM's reading of the whole
   conversation (handles multilingual chats, corrections, multi-part claims)
   and only falls back to keywords when the model output is unusable.
"""
from __future__ import annotations

import re

from code.schemas.taxonomy import AUTO, TAXONOMY

_COLOURS = r"red|blue|black|white|silver|grey|gray|green|yellow|orange|brown|gold|golden|maroon|beige|purple|pink|navy"
_IDENTITY_RE = re.compile(
    rf"\b(?:{_COLOURS})\b|\b(?:colou?r|licen[cs]e plate|number plate|plate number|registration|make and model|"
    r"model number|serial number|which (?:car|vehicle|laptop|device|box|package)|"
    r"other (?:car|vehicle|laptop|device)s?|same (?:car|vehicle|laptop|device|box|package))\b",
    re.IGNORECASE,
)


def identity_relevant(user_claim: str) -> bool:
    """True when the conversation identifies the specific item (colour, plate, model, "which/other vehicle")."""
    return bool(_IDENTITY_RE.search(user_claim or ""))


_CUSTOMER_RE = re.compile(r"(?:Customer|User|Claimant)\s*:\s*([^|]+)", flags=re.IGNORECASE)


def customer_text(user_claim: str) -> str:
    lines = _CUSTOMER_RE.findall(user_claim or "")
    return (" ".join(line.strip() for line in lines) if lines else (user_claim or "")).lower()


def run(user_claim: str, claim_object: str) -> dict:
    """Keyword-based extraction using the taxonomy's keywords for this object type."""
    obj = TAXONOMY.resolve_object(claim_object)
    text = customer_text(user_claim)

    # Issue: taxonomy order = priority (specific types like glass_shatter before generic broken_part).
    claimed_issue = "unknown"
    for issue, keywords, scope in TAXONOMY.issue_keywords():
        if scope and obj not in scope and obj != AUTO:
            continue
        if any(re.search(rf"\b{re.escape(k)}\b", text) for k in keywords):
            claimed_issue = issue
            break
    if obj == "package" and claimed_issue == "dent":
        claimed_issue = "crushed_packaging"

    hits: list[tuple[int, str]] = []
    for part, keywords in TAXONOMY.part_keywords(obj).items():
        positions = [m.start() for k in keywords for m in re.finditer(rf"\b{re.escape(k)}\b", text)]
        if positions:
            hits.append((min(positions), part))
    hits.sort()
    parts = [part for _, part in hits]
    # Generic whole-object parts should not mask a more specific part.
    if len(parts) > 1:
        parts = [p for p in parts if p not in {"body", "box"}] or parts

    return {
        "claimed_issue": claimed_issue,
        "claimed_parts": parts or ["unknown"],
        "claimed_part": parts[0] if parts else "unknown",
        "claim_summary": _summary(user_claim),
        "source": "keywords",
        "confidence": 0.6 if parts and claimed_issue != "unknown" else 0.4,
    }


def merge_with_model(keyword_claim: dict, model_claim: dict | None, claim_object: str) -> dict:
    """Prefer the LLM's conversation-level reading; keep keywords as fallback."""
    if not isinstance(model_claim, dict):
        return keyword_claim
    claim_object = TAXONOMY.resolve_object(claim_object)
    issue = TAXONOMY.normalize_issue(model_claim.get("claimed_issue"), claim_object)
    raw_parts = model_claim.get("claimed_parts") or [model_claim.get("claimed_part")]
    if isinstance(raw_parts, str):
        raw_parts = [p.strip() for p in raw_parts.replace(",", ";").split(";")]
    parts: list[str] = []
    for value in raw_parts:
        part = TAXONOMY.normalize_part(value, claim_object)
        if part != "unknown" and part not in parts:
            parts.append(part)

    merged = dict(keyword_claim)
    if issue != "unknown":
        merged["claimed_issue"] = issue
    if len(parts) > 1:
        parts = [p for p in parts if p not in {"body", "box"}] or parts
    if claim_object == "package" and merged.get("claimed_issue") == "missing_part":
        parts = ["contents" if p == "item" else p for p in parts]
    if parts:
        merged["claimed_parts"] = parts
        merged["claimed_part"] = parts[0]
    summary = str(model_claim.get("claim_summary") or "").strip()
    if summary:
        merged["claim_summary"] = summary[:300]
    merged["source"] = "model" if (issue != "unknown" or parts) else keyword_claim.get("source", "keywords")
    merged["confidence"] = 0.9 if merged["source"] == "model" else keyword_claim.get("confidence", 0.4)
    return merged


def _summary(user_claim: str) -> str:
    lines = _CUSTOMER_RE.findall(user_claim or "")
    return (lines[-1].strip() if lines else (user_claim or "")[:180])[:300]

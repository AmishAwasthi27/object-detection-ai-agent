"""Judge Agent: deterministic, auditable decision policy over the visual findings.

Policy (in order):
 1. No usable image                       -> not_enough_information
 2. Claimed object absent / other object  -> contradicted (wrong_object, claim_mismatch)
 3. Identity-dependent claim whose photos show different items -> not_enough_information
    (wrong_object, claim_mismatch, manual review)
 4. Per claimed part:
      part not inspectable                -> not_visible
      part visible, undamaged             -> no_damage   (contradicts claim)
      part visible, other damage type     -> mismatch    (contradicts claim)
      part visible, claimed damage        -> supported
 5. Combine parts: any contradiction -> contradicted; all supported -> supported;
    some supported + rest not visible -> supported + manual review; none visible -> NEI.
User history and text found in images/chat never change the status; they only add risk flags.
"""
from __future__ import annotations

from code.schemas.taxonomy import TAXONOMY
from code.schemas.vocab import normalize_flags

def _damage() -> set[str]:
    return TAXONOMY.damage_types()


def _family(issue: str) -> set[str]:
    """The claimed issue plus the visible issue types that count as confirming it (taxonomy `related`)."""
    return TAXONOMY.related(issue)


def _severity(issue: str) -> str:
    return TAXONOMY.default_severity(issue)


AUTHENTICITY = {"non_original_image", "possible_manipulation"}
LOW_CONFIDENCE = 0.5


def issue_matches(claimed: str, observed: str) -> bool:
    if observed not in _damage():
        return False
    if claimed in {"unknown", "none", ""}:
        return True  # claim did not name a damage type; any visible damage on the claimed part supports it
    return observed in _family(claimed)


def run(claim: dict, visual: dict, history: dict) -> dict:
    flags: list[str] = list(visual.get("risk_flags", []))
    flags += history.get("risk_flags", [])
    claimed_issue = claim.get("claimed_issue", "unknown")
    claimed_parts = [p for p in claim.get("claimed_parts", []) if p != "unknown"]
    images = visual.get("images", [])
    image_ids = visual.get("image_ids", [])
    bad_ids = set(visual.get("missing_images", [])) | set(visual.get("unreadable_images", []))
    def _usable(img_id: str) -> bool:
        info = next((im for im in images if im["image_id"] == img_id), None)
        # A stock/screenshot/edited image is still inspected (and flagged); only physically unusable images are dropped.
        return info is None or info["usable"] or bool(AUTHENTICITY & set(info["authenticity_flags"]))

    usable_ids = [i for i in image_ids if i not in bad_ids and _usable(i)]
    auth_issue = bool(AUTHENTICITY & set(flags))
    notes: list[str] = []

    result = {
        "claim_status": "not_enough_information",
        "issue_type": "unknown",
        "object_part": claimed_parts[0] if claimed_parts else visual.get("observed_part", "unknown"),
        "supporting": [],
    }

    # 1. Nothing usable to look at
    if not usable_ids:
        flags += ["damage_not_visible", "manual_review_required"]
        notes.append("None of the submitted images is usable for automated review.")

    # 2. Wrong object
    elif not visual.get("object_present", True) or (images and not any(im["is_claimed_object"] for im in images if im["image_id"] in usable_ids)):
        result.update(claim_status="contradicted", issue_type="unknown", object_part="unknown",
                      supporting=visual.get("supporting_image_ids") or usable_ids[:1])
        flags += ["wrong_object", "claim_mismatch"]
        notes.append(f"The submitted images do not show the claimed {str(claim.get('object') or 'object').replace('_', ' ')}.")

    # 3. Identity-dependent claim (customer names colour/plate/model or other vehicles are in play) and the
    #    photos show different physical items: the damage cannot be tied to the claimed item
    #    (evidence rule REQ_CAR_IDENTITY_OR_SIDE). Mixed-source photos on claims that do not hinge on identity
    #    are judged on the damage, as the labelled samples do.
    elif len(usable_ids) > 1 and not visual.get("images_show_same_item", True) and claim.get("identity_relevant"):
        observed = visual.get("observed_issue_type", "unknown")
        result.update(claim_status="not_enough_information", identity_conflict=True,
                      issue_type=observed if observed in _damage() else "unknown",
                      supporting=usable_ids[:3])
        flags += ["wrong_object", "claim_mismatch", "manual_review_required"]
        reason = visual.get("identity_reason", "")
        notes.append("The submitted images appear to show different items, so the damage cannot be tied to the "
                     "claimed one" + (f" ({reason.rstrip('.')})." if reason else "."))

    else:
        _judge_parts(claim, claimed_issue, claimed_parts, visual, usable_ids, result, flags, notes)

    status = result["claim_status"]
    if status == "not_enough_information" and not result.get("identity_conflict"):
        result["issue_type"] = "unknown"
        result["supporting"] = []

    # Severity: model estimate, made consistent with the final issue type.
    issue = result["issue_type"]
    if status == "not_enough_information" or issue == "unknown":
        severity = "unknown"
    elif issue == "none":
        severity = "none"
    else:
        # Rubric by issue type (the VLM systematically over-rates severity); the model may only escalate
        # structural failures to high.
        severity = _severity(issue)
        if visual.get("severity") == "high" and (issue in {"broken_part", "missing_part", "glass_shatter"} or _severity(issue) == "high"):
            severity = "high"

    if "wrong_object" in flags:
        flags = [f for f in flags if f not in {"damage_not_visible", "wrong_angle", "wrong_object_part"}]
    if status == "not_enough_information" and "wrong_angle" in flags:
        flags = [f for f in flags if f != "wrong_object_part"]
    if status == "supported":
        flags = [f for f in flags if f not in {"claim_mismatch", "wrong_object", "wrong_object_part"}]

    # Manual review triggers (risk context only).
    low_confidence = visual.get("confidence", 1.0) < LOW_CONFIDENCE and status != "not_enough_information"
    if auth_issue or "text_instruction_present" in flags or low_confidence:
        flags.append("manual_review_required")

    supporting = [i for i in image_ids if i in set(result["supporting"]) and i in usable_ids] or (
        [] if status == "not_enough_information" else usable_ids[:1]
    )
    valid_image = bool(usable_ids) and not bad_ids and not auth_issue
    if not usable_ids or (status == "not_enough_information" and {"cropped_or_obstructed", "blurry_image"} & set(flags) and len(usable_ids) <= 1):
        valid_image = False

    return {
        "claim_status": status,
        "issue_type": issue,
        "object_part": result["object_part"],
        "severity": severity,
        "evidence_standard_met": status != "not_enough_information",
        "evidence_standard_met_reason": _evidence_reason(status, visual, notes),
        "supporting_image_ids": ";".join(supporting) if supporting else "none",
        "valid_image": valid_image,
        "risk_flags": normalize_flags(flags),
        "claim_status_justification": _justification(status, visual, history, notes, flags),
    }


def _judge_parts(claim, claimed_issue, claimed_parts, visual, usable_ids, result, flags, notes) -> None:
    findings = [f for f in visual.get("part_findings", []) if f["part"] != "unknown"]
    by_part = {f["part"]: f for f in findings}
    if not claimed_parts:
        claimed_parts = [f["part"] for f in findings] or [visual.get("observed_part", "unknown")]
    if claimed_parts and claimed_parts[0] not in by_part and visual.get("observed_part") == claimed_parts[0]:
        by_part[claimed_parts[0]] = {
            "part": claimed_parts[0],
            "part_visible": visual.get("observed_issue_type") != "unknown",
            "observed_issue": visual.get("observed_issue_type", "unknown"),
            "matches_claim": False,
            "evidence_image_ids": visual.get("supporting_image_ids", []),
        }

    states: list[tuple[str, str, dict]] = []
    for part in claimed_parts:
        f = by_part.get(part)
        if not f or not f["part_visible"] or f["observed_issue"] == "unknown":
            states.append(("not_visible", part, f or {}))
        elif f["observed_issue"] == "none":
            states.append(("no_damage", part, f))
        elif issue_matches(claimed_issue, f["observed_issue"]) or (f["matches_claim"] and claimed_issue in _damage()):
            states.append(("supported", part, f))
        else:
            states.append(("mismatch", part, f))

    kinds = [s[0] for s in states]
    evidence_ok = visual.get("evidence_sufficient", True)

    def pick(kind):
        return next(s for s in states if s[0] == kind)

    if "mismatch" in kinds:
        _, part, f = pick("mismatch")
        observed_part = visual.get("observed_part", "unknown")
        if observed_part != "unknown" and visual.get("observed_issue_type") == f["observed_issue"]:
            part = observed_part  # report where the conflicting damage actually is
        result.update(claim_status="contradicted", issue_type=f["observed_issue"], object_part=part, supporting=f["evidence_image_ids"])
        flags.append("claim_mismatch")
        notes.append(f"The {part.replace('_', ' ')} shows {f['observed_issue'].replace('_', ' ')}, not the claimed {claimed_issue.replace('_', ' ')}.")
    elif "supported" in kinds:
        _, part, f = pick("supported")
        result.update(claim_status="supported", issue_type=_reported_issue(claimed_issue, f), object_part=part,
                      supporting=f["evidence_image_ids"])
        if "not_visible" in kinds or "no_damage" in kinds:
            # Partial verification of a multi-part claim: supported for the verified part, human checks the rest.
            flags.append("manual_review_required")
            other = [s[1] for s in states if s[0] != "supported"]
            notes.append(f"Claimed damage verified on {part.replace('_', ' ')}; not verified on {', '.join(other)}.")
    elif "no_damage" in kinds and evidence_ok:
        _, part, f = pick("no_damage")
        result.update(claim_status="contradicted", issue_type="none", object_part=part, supporting=f["evidence_image_ids"])
        flags.append("damage_not_visible")
        what = "the claimed " + claimed_issue.replace("_", " ") if claimed_issue in _damage() else "damage"
        notes.append(f"The {part.replace('_', ' ')} is clearly visible and shows no sign of {what}.")
    else:
        observed_issue = visual.get("observed_issue_type", "unknown")
        observed_part = visual.get("observed_part", "unknown")
        if (evidence_ok and observed_issue in _damage() and observed_part not in {"unknown", *claimed_parts}):
            # The claimed part is fine/absent, but damage is shown on a different part.
            result.update(claim_status="contradicted", issue_type=observed_issue, object_part=observed_part,
                          supporting=visual.get("supporting_image_ids", []))
            flags += ["claim_mismatch", "wrong_object_part"]
            notes.append(f"Visible damage is on the {observed_part.replace('_', ' ')}, not the claimed {', '.join(claimed_parts)}.")
        else:
            flags += ["damage_not_visible"] + (["wrong_angle"] if usable_ids else [])
            notes.append(f"The claimed {', '.join(p.replace('_', ' ') for p in claimed_parts)} cannot be inspected clearly in the submitted images.")


def _reported_issue(claimed: str, finding: dict) -> str:
    """When the visible damage confirms the claim, report it in the claim's own (equal or milder) taxonomy.

    e.g. claimed crack, model says glass_shatter -> crack; claimed scratch on a bumper that is also dented -> scratch.
    Never upgrades: a claimed glass_shatter with only a hairline crack stays crack.
    """
    observed = finding["observed_issue"]
    if claimed not in _damage():
        return observed
    rank = {"none": 0, "low": 1, "medium": 2, "high": 3, "unknown": 2}
    milder_or_equal = rank[_severity(claimed)] <= rank[_severity(observed)]
    if milder_or_equal and (observed in _family(claimed) or finding.get("matches_claim")):
        return claimed
    return observed


def _evidence_reason(status: str, visual: dict, notes: list[str]) -> str:
    reason = visual.get("evidence_reason", "")
    if status == "not_enough_information":
        return reason if reason and not visual.get("evidence_sufficient", False) else (notes[0] if notes else "The images are insufficient to evaluate the claim.")
    return reason if reason and visual.get("evidence_sufficient", True) else "The relevant object and part are visible enough to evaluate the claim."


def _justification(status: str, visual: dict, history: dict, notes: list[str], flags: list[str]) -> str:
    parts = []
    model_text = visual.get("justification", "")
    if notes:
        parts.append(notes[0])
    if model_text and model_text not in parts:
        parts.append(model_text)
    if "text_instruction_present" in flags:
        parts.append("Instruction-like text in the claim/images was ignored.")
    if "user_history_risk" in flags or "manual_review_required" in history.get("risk_flags", []):
        parts.append(f"History (risk context only): {history.get('history_summary', '')}".strip())
    return " ".join(p.strip() for p in parts if p).strip()[:600] or f"Decision: {status}."

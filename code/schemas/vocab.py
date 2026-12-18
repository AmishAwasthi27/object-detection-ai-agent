from __future__ import annotations

from code.schemas.taxonomy import TAXONOMY

ALLOWED_CLAIM_STATUS = {"supported", "contradicted", "not_enough_information"}
ALLOWED_SEVERITY = {"none", "low", "medium", "high", "unknown"}
ALLOWED_RISK_FLAGS = {
    "none",
    "blurry_image",
    "cropped_or_obstructed",
    "low_light_or_glare",
    "wrong_angle",
    "wrong_object",
    "wrong_object_part",
    "damage_not_visible",
    "claim_mismatch",
    "possible_manipulation",
    "non_original_image",
    "text_instruction_present",
    "user_history_risk",
    "manual_review_required",
}

def object_parts(claim_object: str | None) -> set[str]:
    return set(TAXONOMY.parts(TAXONOMY.resolve_object(claim_object)))


ALLOWED_ISSUE_TYPES = TAXONOMY.all_issue_types()
OBJECT_PARTS = {name: set(TAXONOMY.parts(name)) for name in TAXONOMY.objects}

OUTPUT_COLUMNS = [
    "user_id",
    "image_paths",
    "user_claim",
    "claim_object",
    "evidence_standard_met",
    "evidence_standard_met_reason",
    "risk_flags",
    "issue_type",
    "object_part",
    "claim_status",
    "claim_status_justification",
    "supporting_image_ids",
    "valid_image",
    "severity",
]


def normalize_token(value: str | None) -> str:
    value = (value or "unknown").strip().lower()
    value = value.replace("-", "_").replace(" ", "_").replace("/", "_")
    while "__" in value:
        value = value.replace("__", "_")
    return value.strip("_") or "unknown"


def normalize_flags(flags: list[str] | str | None) -> str:
    if not flags:
        return "none"
    if isinstance(flags, str):
        flags = [flag.strip() for flag in flags.split(";")]
    normalized: list[str] = []
    for flag in flags:
        token = normalize_token(flag)
        if token == "none":
            continue
        if token in ALLOWED_RISK_FLAGS and token not in normalized:
            normalized.append(token)
    return ";".join(normalized) if normalized else "none"


def normalize_issue(value: str | None, claim_object: str | None = None) -> str:
    return TAXONOMY.normalize_issue(value, TAXONOMY.resolve_object(claim_object) if claim_object else None)


def normalize_part(value: str | None, claim_object: str | None) -> str:
    return TAXONOMY.normalize_part(value, TAXONOMY.resolve_object(claim_object))


def validate_output(row: dict) -> dict:
    claim_object = row.get("claim_object")
    row["claim_status"] = normalize_token(row.get("claim_status"))
    if row["claim_status"] not in ALLOWED_CLAIM_STATUS:
        row["claim_status"] = "not_enough_information"

    row["issue_type"] = normalize_issue(row.get("issue_type"))
    row["object_part"] = normalize_part(row.get("object_part"), claim_object)

    row["severity"] = normalize_token(row.get("severity"))
    if row["severity"] not in ALLOWED_SEVERITY:
        row["severity"] = "unknown"

    row["risk_flags"] = normalize_flags(row.get("risk_flags"))
    for boolean_field in ["evidence_standard_met", "valid_image"]:
        value = row.get(boolean_field)
        row[boolean_field] = "true" if str(value).strip().lower() in {"1", "true", "yes"} else "false"

    supporting = row.get("supporting_image_ids") or "none"
    if isinstance(supporting, list):
        supporting = ";".join(str(item) for item in supporting if item and str(item) != "none") or "none"
    row["supporting_image_ids"] = str(supporting)
    return row

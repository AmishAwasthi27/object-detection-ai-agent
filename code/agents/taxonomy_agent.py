"""Taxonomy Agent: learns the vocabulary for object types it has never seen.

When a CSV contains e.g. `claim_object = bicycle`, one text-only LLM call
(cached) proposes the bicycle's inspectable parts, part keywords, any extra
issue types (e.g. `flat_tire`) and a minimum-evidence rule. The result is
validated, saved to code/config/learned_objects.json (reviewable / editable)
and reused for every later row and run, so labels stay consistent.
Without an API key the object falls back to an open vocabulary.
"""
from __future__ import annotations

import json
import re
import sys

from code.schemas.taxonomy import AUTO, TAXONOMY, token
from code.utils import llm

_SEVERITIES = {"low", "medium", "high"}


def ensure_objects(object_names: list[str]) -> dict[str, str]:
    """Make sure every object type in the input is known. Returns {raw: canonical}."""
    mapping: dict[str, str] = {}
    for raw in object_names:
        obj = TAXONOMY.resolve_object(raw)
        if obj != AUTO and not TAXONOMY.is_known(obj) and not TAXONOMY.is_open(obj):
            learned = learn_object(obj)
            if learned:
                print(f"[taxonomy] learned new object type '{obj}': parts={learned}", file=sys.stderr)
            else:
                TAXONOMY.mark_open(obj)
                print(f"[taxonomy] '{obj}' not learnable; using open part vocabulary", file=sys.stderr)
        mapping[raw] = obj
    return mapping


def learn_object(obj: str) -> list[str] | None:
    known_issues = {name: info.get("description", "") for name, info in TAXONOMY.data["issue_types"].items()
                    if not info.get("objects")}
    example = TAXONOMY.objects.get("laptop", {}).get("parts", {})
    prompt = f"""You are designing the label vocabulary for a photo-based damage/condition claim reviewer.
New object type: "{obj}"

Return ONLY JSON:
{{
  "aliases": ["<other names people use for this object type, snake_case>"],
  "parts": {{"<part_name in snake_case>": ["<1-4 lowercase keywords customers might use for this part>"]}},
  "extra_issue_types": {{"<snake_case issue>": {{"description": "", "default_severity": "low|medium|high",
                          "related": ["<existing issue types it is close to>"], "keywords": [""]}}}},
  "minimum_evidence": "<one sentence: what the photos must show to evaluate a claim about this object>",
  "notes": "<one sentence of reviewer guidance specific to this object, or empty>"
}}
Rules:
- 6 to 14 parts that a reviewer can see in a photo; include "body" (whole object / unspecified area).
  Use specific, mutually exclusive parts. Example for laptop: {sorted(example)}.
- Existing generic issue types (reuse them, do NOT redefine): {json.dumps(known_issues)}
- Add extra_issue_types only for damage that none of the existing types describes (0-4 entries, often 0).
"""
    try:
        raw = llm.review(prompt, [])
    except Exception as exc:  # noqa: BLE001 - no key / quota / bad JSON -> open vocabulary
        print(f"[taxonomy] could not learn '{obj}': {exc}", file=sys.stderr)
        return None

    parts: dict[str, list[str]] = {}
    for name, keywords in (raw.get("parts") or {}).items():
        part = token(name)
        if re.match(r"^[a-z][a-z0-9_]{0,39}$", part) and part != "unknown":
            kws = [str(k).strip().lower() for k in (keywords or []) if str(k).strip()][:6]
            parts[part] = kws or [part.replace("_", " ")]
    if len(parts) < 2:
        return None
    parts.setdefault("body", ["body", "whole", "overall"])

    extra = {}
    for name, info in (raw.get("extra_issue_types") or {}).items():
        issue = token(name)
        if not isinstance(info, dict) or issue in TAXONOMY.data["issue_types"] or not re.match(r"^[a-z][a-z0-9_]{0,39}$", issue):
            continue
        severity = str(info.get("default_severity", "medium")).lower()
        extra[issue] = {
            "description": str(info.get("description", ""))[:200],
            "default_severity": severity if severity in _SEVERITIES else "medium",
            "related": [r for r in (token(x) for x in info.get("related") or []) if r in TAXONOMY.data["issue_types"]],
            "keywords": [str(k).lower() for k in info.get("keywords") or [] if str(k).strip()][:6],
        }

    spec = {
        "aliases": [a for a in (token(x) for x in raw.get("aliases") or []) if a not in {obj, "unknown"}][:8],
        "parts": parts,
        "part_aliases": {},
        "minimum_evidence": str(raw.get("minimum_evidence") or "")[:300],
        "notes": str(raw.get("notes") or "")[:300],
        "learned": True,
        "extra_issue_types": extra,
    }
    TAXONOMY.add_object(obj, spec, persist=True)
    return sorted(parts)

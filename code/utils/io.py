from __future__ import annotations

import csv
import re
from pathlib import Path

from code.schemas.vocab import OUTPUT_COLUMNS, validate_output

DECISION_COLUMNS = OUTPUT_COLUMNS[4:]
CANONICAL_INPUT = ["user_id", "image_paths", "user_claim", "claim_object"]

# Normalised header names (lowercase, alphanumerics only) that map to each canonical input column.
COLUMN_ALIASES = {
    "user_id": ["userid", "user", "customerid", "customer", "clientid", "claimantid", "claimant", "accountid",
                "account", "memberid", "policyholderid", "uid"],
    "image_paths": ["imagepaths", "imagepath", "images", "image", "imagefiles", "imagefile", "photos", "photo",
                    "photopaths", "pictures", "picture", "files", "attachments", "attachment", "media", "evidence",
                    "imageurls", "imgs", "img"],
    "user_claim": ["userclaim", "claim", "claimtext", "description", "complaint", "text", "message", "conversation",
                   "chat", "transcript", "notes", "comment", "comments", "issue", "issuedescription", "details",
                   "report", "customermessage", "statement"],
    "claim_object": ["claimobject", "object", "objecttype", "item", "itemtype", "product", "producttype", "category",
                     "asset", "assettype", "type", "devicetype", "device", "goods"],
}
_HINTS = {
    "image_paths": ["image", "photo", "picture", "img", "attachment", "file"],
    "user_claim": ["claim", "descr", "text", "message", "chat", "comment", "complaint", "transcript", "note"],
    "claim_object": ["object", "item", "product", "category", "asset", "device"],
    "user_id": ["user", "customer", "client", "claimant", "account", "member"],
}


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def read_csv(path: Path) -> list[dict]:
    if not path or not Path(path).exists():
        return []
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        sample = handle.read(4096)
        handle.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        return list(csv.DictReader(handle, dialect=dialect))


def _norm_header(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower())


def detect_columns(header: list[str], overrides: dict[str, str] | None = None) -> dict[str, list[str]]:
    """Map canonical input fields to the CSV's actual column(s).

    image_paths may map to several columns (e.g. image_1, image_2, image_3). Unmapped fields map to [].
    """
    overrides = overrides or {}
    mapping: dict[str, list[str]] = {}
    used: set[str] = set()
    for field in ["image_paths", "user_claim", "claim_object", "user_id"]:
        if field in overrides:
            cols = [c.strip() for c in overrides[field].split("+") if c.strip()]
            missing = [c for c in cols if c not in header]
            if missing:
                raise SystemExit(f"--columns: {missing} not found in CSV header {header}")
            mapping[field] = cols
            used.update(cols)
            continue
        exact = [h for h in header if h not in used and _norm_header(h) in COLUMN_ALIASES[field]]
        if field == "image_paths":
            numbered = [h for h in header if h not in used and re.match(r"^(image|img|photo|picture)s?_?\d+$", _norm_header(h).replace("_", ""))]
            cols = exact or numbered
        else:
            cols = exact[:1]
        if not cols:
            cols = [h for h in header if h not in used and any(k in _norm_header(h) for k in _HINTS[field])]
            cols = cols if field == "image_paths" else cols[:1]
        mapping[field] = cols
        used.update(cols)
    return mapping


def canonical_row(raw: dict, mapping: dict[str, list[str]]) -> dict:
    def value(field: str) -> str:
        return " ; ".join(str(raw.get(c) or "").strip() for c in mapping.get(field, []) if str(raw.get(c) or "").strip())

    return {
        "user_id": value("user_id"),
        "image_paths": ";".join(split_image_field(value("image_paths"))),
        "user_claim": value("user_claim"),
        "claim_object": value("claim_object"),
    }


def split_image_field(value: str) -> list[str]:
    parts = re.split(r"\s*[;|\n]\s*", value or "")
    if len(parts) == 1 and "," in parts[0]:
        parts = parts[0].split(",")
    return [p.strip().strip('"').strip("'") for p in parts if p.strip()]


def is_challenge_format(header: list[str]) -> bool:
    return all(c in header for c in CANONICAL_INPUT)


def write_output_csv(rows: list[dict], path: Path, columns: list[str] | None = None) -> None:
    columns = columns or OUTPUT_COLUMNS
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in columns})


def image_id(image_path: str) -> str:
    return Path(image_path).stem


def resolve_image_paths(root: Path, image_paths: str, search_dirs: list[Path] | None = None) -> list[Path]:
    """Resolve each path: absolute, then each search dir (--image-root, CSV folder), dataset/, repo root."""
    bases = list(search_dirs or []) + [root / "dataset", root]
    resolved = []
    for item in split_image_field(image_paths):
        item = item.replace("\\", "/")
        candidate = Path(item)
        if not candidate.is_absolute():
            candidate = next((b / item for b in bases if (b / item).exists()), bases[0] / item if bases else Path(item))
        resolved.append(candidate)
    return resolved

"""Data-driven vocabulary: object types, their parts, issue types, severities.

Sources (later ones extend/override earlier ones):
  1. code/config/taxonomy.json            built-in (car, laptop, package)
  2. code/config/learned_objects.json     object types learned automatically from new CSVs
  3. any file given via --taxonomy or the TAXONOMY_FILE env var (`;`-separated for several)

Nothing in the pipeline hardcodes an object type; everything asks this module.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"
DEFAULT_FILE = CONFIG_DIR / "taxonomy.json"
LEARNED_FILE = CONFIG_DIR / "learned_objects.json"
AUTO = "auto"
_TOKEN_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


def token(value) -> str:
    value = str(value or "").strip().lower()
    value = re.sub(r"[\s\-/]+", "_", value)
    value = re.sub(r"[^a-z0-9_]", "", value)
    value = re.sub(r"_+", "_", value).strip("_")
    return value or "unknown"


def _deep_merge(base: dict, extra: dict) -> dict:
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


class Taxonomy:
    def __init__(self, data: dict):
        self.data = data
        self.data.setdefault("issue_types", {})
        self.data.setdefault("issue_aliases", {})
        self.data.setdefault("objects", {})
        self.data.setdefault("generic_parts", ["body", "surface", "front", "back", "top", "bottom", "side", "corner"])
        self._open_objects: dict[str, dict] = {}

    # ------------------------------------------------------------------ loading
    @classmethod
    def load(cls, extra_files: list[Path] | None = None) -> "Taxonomy":
        data = json.loads(DEFAULT_FILE.read_text(encoding="utf-8"))
        files = [LEARNED_FILE] + list(extra_files or [])
        env = os.getenv("TAXONOMY_FILE")
        if env:
            files += [Path(p) for p in env.split(";") if p.strip()]
        for path in files:
            if path.exists():
                _deep_merge(data, json.loads(path.read_text(encoding="utf-8")))
        return cls(data)

    def extend_from_file(self, path: Path) -> None:
        _deep_merge(self.data, json.loads(path.read_text(encoding="utf-8")))

    # ------------------------------------------------------------------ objects
    @property
    def objects(self) -> dict:
        return self.data["objects"]

    def resolve_object(self, name) -> str:
        """Canonical object name: alias-aware, singular, '' -> 'auto'."""
        raw = token(name)
        if raw in {"unknown", "", "auto", "any", "none"}:
            return AUTO
        for candidate in (raw, raw.rstrip("s"), raw[:-2] if raw.endswith("es") else raw):
            if candidate in self.objects:
                return candidate
        for obj, spec in self.objects.items():
            if raw in spec.get("aliases", []) or raw.rstrip("s") in spec.get("aliases", []):
                return obj
        return raw

    def is_known(self, obj: str) -> bool:
        return obj in self.objects

    def is_open(self, obj: str) -> bool:
        """Open vocabulary: any snake_case part name is accepted (auto mode / unlearnable objects)."""
        return obj == AUTO or obj in self._open_objects or bool(self.objects.get(obj, {}).get("open_vocabulary"))

    def mark_open(self, obj: str) -> None:
        self._open_objects[obj] = {}

    def parts(self, obj: str) -> list[str]:
        spec = self.objects.get(obj)
        names = list(spec["parts"]) if spec else list(self.data["generic_parts"])
        return sorted(set(names)) + ["unknown"]

    def part_keywords(self, obj: str) -> dict[str, list[str]]:
        spec = self.objects.get(obj)
        if not spec:
            return {p: [p.replace("_", " ")] for p in self.data["generic_parts"]}
        return {p: (kw or [p.replace("_", " ")]) for p, kw in spec["parts"].items()}

    def notes(self, obj: str) -> str:
        return self.objects.get(obj, {}).get("notes", "")

    def evidence_hint(self, obj: str) -> str:
        return self.objects.get(obj, {}).get("minimum_evidence", "")

    def add_object(self, name: str, spec: dict, persist: bool = True) -> None:
        self.objects[name] = spec
        for issue, info in (spec.pop("extra_issue_types", None) or {}).items():
            self.data["issue_types"].setdefault(issue, {**info, "objects": [name]})
        if persist:
            learned = json.loads(LEARNED_FILE.read_text(encoding="utf-8")) if LEARNED_FILE.exists() else {}
            learned.setdefault("objects", {})[name] = spec
            extra_issues = {k: v for k, v in self.data["issue_types"].items() if name in v.get("objects", []) and len(v.get("objects", [])) == 1}
            if extra_issues:
                learned.setdefault("issue_types", {}).update(extra_issues)
            LEARNED_FILE.parent.mkdir(parents=True, exist_ok=True)
            LEARNED_FILE.write_text(json.dumps(learned, indent=2, ensure_ascii=False), encoding="utf-8")

    # ------------------------------------------------------------------ issues
    def issue_types(self, obj: str | None = None) -> list[str]:
        """Issue types allowed for this object (global ones + object-specific ones)."""
        allowed = []
        for name, info in self.data["issue_types"].items():
            scope = info.get("objects")
            if not scope or obj is None or obj == AUTO or obj in scope or not self.is_known(obj):
                allowed.append(name)
        return allowed

    def all_issue_types(self) -> set[str]:
        return set(self.data["issue_types"])

    def damage_types(self) -> set[str]:
        return self.all_issue_types() - {"none", "unknown"}

    def issue_info(self, issue: str) -> dict:
        return self.data["issue_types"].get(issue, {})

    def related(self, issue: str) -> set[str]:
        return {issue, *self.issue_info(issue).get("related", [])}

    def default_severity(self, issue: str) -> str:
        return self.issue_info(issue).get("default_severity", "medium" if issue in self.damage_types() else "unknown")

    def issue_keywords(self) -> list[tuple[str, list[str], list[str] | None]]:
        return [(n, i.get("keywords", []), i.get("objects")) for n, i in self.data["issue_types"].items() if i.get("keywords")]

    # ------------------------------------------------------------------ normalisation
    def normalize_issue(self, value, obj: str | None = None) -> str:
        t = token(value)
        t = self.data["issue_aliases"].get(t, t)
        if t in self.data["issue_types"]:
            return t
        if t.endswith("s") and t[:-1] in self.data["issue_types"]:
            return t[:-1]
        return "unknown"

    def normalize_part(self, value, obj: str | None) -> str:
        t = token(value)
        if t == "unknown":
            return t
        spec = self.objects.get(obj or "", {})
        t = spec.get("part_aliases", {}).get(t, t)
        if t in spec.get("parts", {}):
            return t
        if t.endswith("s") and t[:-1] in spec.get("parts", {}):
            return t[:-1]
        if obj and self.is_open(obj):
            return t if _TOKEN_RE.match(t) else "unknown"
        if not spec and t in self.data["generic_parts"]:
            return t
        return "unknown"


TAXONOMY = Taxonomy.load()


def reload(extra_files: list[Path] | None = None) -> Taxonomy:
    """Rebuild the shared instance in place (used by --taxonomy)."""
    fresh = Taxonomy.load(extra_files)
    TAXONOMY.data = fresh.data
    TAXONOMY._open_objects = {}
    return TAXONOMY

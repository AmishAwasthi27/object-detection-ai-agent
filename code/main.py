"""Entry point: python code/main.py --input any.csv --output out.csv  (see code/README.md)"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except Exception:  # noqa: BLE001 - python-dotenv is optional
    pass

from code.agents import taxonomy_agent
from code.graph import build_graph, fallback_output, review_claim
from code.schemas import taxonomy
from code.utils import llm
from code.utils.io import (
    DECISION_COLUMNS,
    OUTPUT_COLUMNS,
    canonical_row,
    detect_columns,
    is_challenge_format,
    project_root,
    read_csv,
    write_output_csv,
)


def _sibling_or_default(input_csv: Path, explicit: Path | None, name: str, use_default: bool) -> Path | None:
    if explicit:
        return explicit
    sibling = input_csv.parent / name
    if sibling.exists():
        return sibling
    default = project_root() / "dataset" / name
    return default if use_default and default.exists() else None


def run(
    input_csv: Path,
    output_csv: Path,
    history_csv: Path | None = None,
    requirements_csv: Path | None = None,
    limit: int | None = None,
    verbose: bool = True,
    columns: dict[str, str] | None = None,
    image_root: Path | None = None,
    taxonomy_file: Path | None = None,
    default_object: str | None = None,
) -> list[dict]:
    root = project_root()
    if taxonomy_file:
        taxonomy.TAXONOMY.extend_from_file(taxonomy_file)
    rows = read_csv(input_csv)
    if not rows:
        raise SystemExit(f"No rows found in {input_csv}")
    header = list(rows[0].keys())
    mapping = detect_columns(header, columns)
    if not mapping["image_paths"]:
        raise SystemExit(f"Could not find an image column in {header}. Use --columns image_paths=<column>.")
    if not mapping["user_claim"]:
        raise SystemExit(f"Could not find a claim/description column in {header}. Use --columns user_claim=<column>.")
    challenge = is_challenge_format(header)
    if verbose:
        print("Column mapping:", {k: v or "(not present)" for k, v in mapping.items()}, file=sys.stderr)
    if limit:
        rows = rows[:limit]

    # Optional context files: explicit flag > file next to the input CSV > bundled dataset (challenge format only).
    history_rows = read_csv(_sibling_or_default(input_csv, history_csv, "user_history.csv", challenge))
    requirements = read_csv(_sibling_or_default(input_csv, requirements_csv, "evidence_requirements.csv", True))
    search_dirs = [d for d in [image_root, input_csv.resolve().parent] if d]

    canon = [canonical_row(raw, mapping) for raw in rows]
    for row in canon:
        if not row["claim_object"] and default_object:
            row["claim_object"] = default_object
    object_map = taxonomy_agent.ensure_objects(sorted({r["claim_object"] for r in canon}))
    graph = build_graph()

    outputs: list[dict] = []
    quota_hit = False
    for index, (raw, row) in enumerate(zip(rows, canon), start=1):
        row["_object"] = object_map.get(row["claim_object"], taxonomy.AUTO)
        started = time.perf_counter()
        state = {"row": row, "root": root, "history_rows": history_rows, "evidence_requirements": requirements,
                 "search_dirs": search_dirs}
        if quota_hit:
            out = fallback_output(row, "model quota exhausted; re-run later (cached rows are reused)")
        else:
            try:
                out = graph.invoke(state)["output"] if graph is not None else review_claim(**state)
            except llm.QuotaExhaustedError as exc:
                quota_hit = True
                print(f"[quota] {exc}. Remaining rows are routed to manual review.", file=sys.stderr)
                out = fallback_output(row, "model quota exhausted; re-run later (cached rows are reused)")
            except Exception as exc:  # noqa: BLE001 - one bad row must not kill the batch
                print(f"[row {index}] review failed: {exc}", file=sys.stderr)
                out = fallback_output(row, f"review error ({type(exc).__name__})")
        if not challenge:
            out = {**raw, **{k: out[k] for k in DECISION_COLUMNS}, "detected_object": out.get("detected_object", row["_object"])}
        outputs.append(out)
        if verbose:
            print(f"[{index}/{len(rows)}] {row['_object'][:12]:<12} {out['claim_status']:<23} {out['issue_type']:<17} "
                  f"{out['object_part']:<14} {out['risk_flags']} ({time.perf_counter() - started:.1f}s)")

    out_columns = OUTPUT_COLUMNS if challenge else header + [c for c in DECISION_COLUMNS + ["detected_object"] if c not in header]
    write_output_csv(outputs, output_csv, out_columns)
    usage = llm.STATS.as_dict()
    if input_csv.name == "claims.csv" and usage["api_calls"] >= max(1, len(rows) // 2):
        # Measured profile of the last live test-set run, used by the evaluation report.
        (root / "evaluation").mkdir(exist_ok=True)
        (root / "evaluation" / "test_usage.json").write_text(json.dumps({**usage, "rows": len(rows)}, indent=2), encoding="utf-8")
    if verbose:
        print("LLM usage:", json.dumps(usage))
    return outputs


def parse_args() -> argparse.Namespace:
    root = project_root()
    parser = argparse.ArgumentParser(description="Verify photo-evidence claims for any object type from any CSV.")
    parser.add_argument("--input", default=str(root / "dataset" / "claims.csv"))
    parser.add_argument("--output", default=str(root / "output.csv"))
    parser.add_argument("--history", default=None, help="user_history.csv (default: dataset/user_history.csv)")
    parser.add_argument("--requirements", default=None, help="evidence_requirements.csv (default: dataset/...)")
    parser.add_argument("--limit", type=int, default=None, help="process only the first N rows")
    parser.add_argument("--columns", default=None,
                        help="override column detection, e.g. 'image_paths=photo1+photo2,user_claim=notes,claim_object=category'")
    parser.add_argument("--image-root", default=None, help="folder that relative image paths are resolved against")
    parser.add_argument("--taxonomy", default=None, help="extra taxonomy JSON (object types, parts, issue types)")
    parser.add_argument("--object", default=None, help="object type for every row when the CSV has no object column")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    written = run(
        Path(args.input),
        Path(args.output),
        Path(args.history) if args.history else None,
        Path(args.requirements) if args.requirements else None,
        args.limit,
        columns=dict(kv.split("=", 1) for kv in args.columns.split(",")) if args.columns else None,
        image_root=Path(args.image_root) if args.image_root else None,
        taxonomy_file=Path(args.taxonomy) if args.taxonomy else None,
        default_object=args.object,
    )
    fallbacks = sum(1 for r in written if r["claim_status_justification"].startswith("Routed to manual review"))
    print(f"Wrote {len(written)} rows to {args.output}" + (f" ({fallbacks} routed to manual review after errors)" if fallbacks else ""))

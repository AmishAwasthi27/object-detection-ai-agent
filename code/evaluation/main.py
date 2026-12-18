"""Evaluate the system on dataset/sample_claims.csv.

python code/evaluation/main.py            # runs the pipeline, then scores it
python code/evaluation/main.py --predictions evaluation/sample_predictions.csv --score-only

Writes evaluation/metrics.json, evaluation/error_analysis.md and evaluation/evaluation_report.md.
Note: few-shot examples are leave-one-out, so a sample row never sees its own label.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from code.main import run
from code.utils import llm
from code.utils.io import project_root, read_csv

CORE_FIELDS = ["claim_status", "issue_type", "object_part", "severity", "evidence_standard_met"]
EXTRA_FIELDS = ["valid_image", "supporting_image_ids"]
METRIC_FIELDS = CORE_FIELDS + EXTRA_FIELDS


def _norm(value) -> str:
    return str(value or "").strip().lower()


def _set(value) -> set[str]:
    return {v.strip() for v in _norm(value).split(";") if v.strip() and v.strip() != "none"}


def score(gold_rows: list[dict], predicted_rows: list[dict]) -> dict:
    n = max(len(gold_rows), 1)
    metrics: dict = {"rows": len(gold_rows)}
    pairs = list(zip(gold_rows, predicted_rows))
    for field in METRIC_FIELDS:
        if field == "supporting_image_ids":
            correct = sum(_set(g.get(field)) == _set(p.get(field)) for g, p in pairs)
        else:
            correct = sum(_norm(g.get(field)) == _norm(p.get(field)) for g, p in pairs)
        metrics[f"{field}_accuracy"] = round(correct / n, 4)

    tp = fp = fn = exact = 0
    for g, p in pairs:
        gs, ps = _set(g.get("risk_flags")), _set(p.get("risk_flags"))
        tp, fp, fn = tp + len(gs & ps), fp + len(ps - gs), fn + len(gs - ps)
        exact += gs == ps
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    metrics["risk_flags_precision"] = round(precision, 4)
    metrics["risk_flags_recall"] = round(recall, 4)
    metrics["risk_flags_f1"] = round(2 * precision * recall / (precision + recall) if precision + recall else 0.0, 4)
    metrics["risk_flags_exact"] = round(exact / n, 4)

    metrics["claim_status_macro_f1"] = round(_macro_f1([_norm(g["claim_status"]) for g, _ in pairs],
                                                       [_norm(p["claim_status"]) for _, p in pairs]), 4)
    metrics["core_row_accuracy"] = round(
        sum(all(_norm(g.get(f)) == _norm(p.get(f)) for f in CORE_FIELDS) for g, p in pairs) / n, 4
    )
    metrics["overall_row_accuracy"] = metrics["core_row_accuracy"]
    return metrics


def _macro_f1(gold: list[str], pred: list[str]) -> float:
    labels = sorted(set(gold) | set(pred))
    scores = []
    for label in labels:
        tp = sum(g == label and p == label for g, p in zip(gold, pred))
        fp = sum(g != label and p == label for g, p in zip(gold, pred))
        fn = sum(g == label and p != label for g, p in zip(gold, pred))
        scores.append(2 * tp / (2 * tp + fp + fn) if tp + fp + fn else 1.0)
    return sum(scores) / len(scores) if scores else 0.0


def error_rows(gold_rows: list[dict], predicted_rows: list[dict]) -> list[dict]:
    errors = []
    for index, (gold, pred) in enumerate(zip(gold_rows, predicted_rows), start=1):
        mismatches = []
        for field in METRIC_FIELDS + ["risk_flags"]:
            if field in {"supporting_image_ids", "risk_flags"}:
                same = _set(gold.get(field)) == _set(pred.get(field))
            else:
                same = _norm(gold.get(field)) == _norm(pred.get(field))
            if not same:
                mismatches.append({"field": field, "expected": gold.get(field, ""), "predicted": pred.get(field, "")})
        if mismatches:
            errors.append({
                "case_id": _case_id(gold.get("image_paths", ""), index),
                "row_number": index,
                "claim_object": gold.get("claim_object", ""),
                "mismatches": mismatches,
                "justification": pred.get("claim_status_justification", ""),
            })
    return errors


def confusion_tables(gold_rows: list[dict], predicted_rows: list[dict]) -> dict:
    tables = {}
    for field in ["claim_status", "issue_type", "severity"]:
        matrix: dict = defaultdict(lambda: defaultdict(int))
        for g, p in zip(gold_rows, predicted_rows):
            matrix[_norm(g.get(field))][_norm(p.get(field))] += 1
        tables[field] = {k: dict(v) for k, v in matrix.items()}
    return tables


def write_error_analysis(errors: list[dict], confusion: dict, path: Path) -> None:
    lines = ["# Error Analysis (sample set)", ""]
    counts = Counter(m["field"] for e in errors for m in e["mismatches"])
    lines += ["## Mismatches by field", ""] + [f"- {k}: {v}" for k, v in counts.most_common()] + [""]
    lines += ["## Confusion tables (rows = expected, columns = predicted)", ""]
    for field, matrix in confusion.items():
        labels = sorted(set(matrix) | {p for row in matrix.values() for p in row})
        lines += [f"### {field}", "", "| expected \\ predicted | " + " | ".join(labels) + " |",
                  "| --- | " + " | ".join("---" for _ in labels) + " |"]
        lines += ["| " + e + " | " + " | ".join(str(matrix.get(e, {}).get(l, 0)) for l in labels) + " |" for e in labels]
        lines.append("")
    lines += ["## Rows", ""]
    for e in errors:
        lines += [f"### {e['case_id']} (row {e['row_number']}, {e['claim_object']})", ""]
        lines += [f"- {m['field']}: expected `{m['expected']}`, predicted `{m['predicted']}`" for m in e["mismatches"]]
        lines += [f"- system justification: {e['justification']}", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def write_report(metrics: dict, usage: dict, runtime: float, path: Path) -> None:
    root = project_root()
    test_rows = read_csv(root / "dataset" / "claims.csv")
    sample_rows = metrics["rows"]
    test_images = sum(len([p for p in r["image_paths"].split(";") if p.strip()]) for r in test_rows)
    calls = max(usage["api_calls"], 1)
    in_per_call = usage["input_tokens"] / calls if usage["api_calls"] else 9000
    out_per_call = usage["output_tokens"] / calls if usage["api_calls"] else 900
    latency = usage["avg_latency_seconds"] or 15.0
    # gemini-2.5-flash paid-tier list price (USD / 1M tokens): input 0.30 (text+image), output 2.50 (incl. thinking).
    test_cost = len(test_rows) * (in_per_call * 0.30 + out_per_call * 2.50) / 1_000_000

    m = metrics
    lines = [
        "# Evaluation Report",
        "",
        "## Pipeline",
        "",
        "```text",
        "Claim Agent (keywords, hint) -> History Agent (risk only) -> Visual Review Agent (1 VLM call: claim",
        "extraction + per-image + per-part findings) -> Judge Agent (deterministic policy) -> Output Validator",
        "```",
        "",
        "## Sample-set accuracy (honest: leave-one-out few-shots, no label replay)",
        "",
        "| metric | value |",
        "| --- | --- |",
    ]
    for key in ["claim_status_accuracy", "claim_status_macro_f1", "issue_type_accuracy", "object_part_accuracy",
                "severity_accuracy", "evidence_standard_met_accuracy", "valid_image_accuracy",
                "supporting_image_ids_accuracy", "risk_flags_f1", "risk_flags_exact", "core_row_accuracy"]:
        lines.append(f"| {key} | {m[key]:.3f} |")
    lines += [
        "",
        f"Sample size is only {sample_rows} rows, so each row is {100 / max(sample_rows, 1):.0f} percentage points; treat differences "
        "of 1-2 rows as noise.",
        "",
        "## Operational analysis",
        "",
        f"- Model: `{llm.model_name()}` (temperature 0, JSON mode). One call per claim; all images of a claim go in that call.",
        f"- Sample run (last live run): {sample_rows} rows, {usage['api_calls']} API calls, {usage['images_sent']} images sent, "
        f"{usage['failures']} failures, total model latency {usage['latency_seconds']:.0f}s; this report run: {usage['cache_hits']} cache hits.",
        f"- Tokens (sample, measured): input {usage['input_tokens']:,}, output {usage['output_tokens']:,} "
        f"(~{in_per_call:,.0f} in / ~{out_per_call:,.0f} out per call).",
        f"- Test set: {len(test_rows)} rows, {test_images} images -> {len(test_rows)} calls, est. "
        f"{len(test_rows) * in_per_call:,.0f} input / {len(test_rows) * out_per_call:,.0f} output tokens.",
        *([f"- Test set measured (last live run): {t['api_calls']} calls, {t['images_sent']} images, input {t['input_tokens']:,} / "
           f"output {t['output_tokens']:,} tokens, {t['failures']} failures, total model latency {t['latency_seconds']:.0f}s "
           f"(~${(t['input_tokens'] * 0.30 + t['output_tokens'] * 2.50) / 1_000_000:.2f} at paid list price)."]
          if (t := _load_json(root / "evaluation" / "test_usage.json")) else []),
        f"- Estimated test cost: ~${test_cost:.2f} at paid gemini-2.5-flash list prices ($0.30/1M input, $2.50/1M output). "
        "Free tier is $0 but capped per model per day (the June run of this repo crashed on a 20 requests/day cap; the runner now degrades gracefully instead).",
        f"- Latency: ~{latency:.1f}s per call; test set ~{len(test_rows) * (latency + 4) / 60:.0f} min sequential with the default 4s spacing.",
        "- Rate limits: client-side spacing (`LLM_MIN_INTERVAL`, default 4s => <=15 RPM), retries honour the server's "
        "`retry in Ns` hint with exponential backoff, and daily-quota errors stop further calls immediately (remaining rows are "
        "routed to manual review instead of crashing; re-running resumes from cache).",
        "- Caching: responses are cached on disk keyed by model + full prompt hash + image content hashes, so re-runs are "
        "free and any prompt change correctly invalidates the cache.",
        "- Images are downscaled to <=1536px on the long side before upload to cut image tokens and latency.",
        "",
        "## Known limitations",
        "",
        "- 20 labeled rows cannot validate the policy statistically; results will move with the model version.",
        "- Missing-contents claims are inherently weak: absence is hard to prove from photos, so they usually end as "
        "not_enough_information.",
        "- Authenticity checks (screenshots, edits, AI images) rely on the VLM; flagged rows always go to manual review.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the system on labeled sample claims.")
    root = project_root()
    out_dir = root / "evaluation"
    parser.add_argument("--input", default=str(root / "dataset" / "sample_claims.csv"))
    parser.add_argument("--predictions", default=str(out_dir / "sample_predictions.csv"))
    parser.add_argument("--score-only", action="store_true", help="score an existing predictions file without calling the model")
    args = parser.parse_args()
    out_dir.mkdir(parents=True, exist_ok=True)

    gold = read_csv(Path(args.input))
    started = time.perf_counter()
    predicted = read_csv(Path(args.predictions)) if args.score_only else run(Path(args.input), Path(args.predictions))
    runtime = time.perf_counter() - started

    metrics = score(gold, predicted)
    errors = error_rows(gold, predicted)
    confusion = confusion_tables(gold, predicted)
    usage = llm.STATS.as_dict()
    live_usage_path = out_dir / "live_usage.json"
    if usage["api_calls"] >= max(1, len(gold) // 2):
        live_usage_path.write_text(json.dumps({**usage, "runtime_seconds": round(runtime, 2)}, indent=2), encoding="utf-8")
    elif live_usage_path.exists():
        # Mostly cached run: report the token/latency profile of the last live run instead of zeros.
        usage = {**json.loads(live_usage_path.read_text(encoding="utf-8")), "cache_hits": usage["cache_hits"]}
        runtime = usage.get("runtime_seconds", runtime)
    (out_dir / "metrics.json").write_text(
        json.dumps({**metrics, "usage": usage, "runtime_seconds": round(runtime, 2), "rows_with_errors": len(errors),
                    "confusion_tables": confusion}, indent=2), encoding="utf-8")
    write_error_analysis(errors, confusion, out_dir / "error_analysis.md")
    if not args.score_only:
        write_report(metrics, usage, runtime, out_dir / "evaluation_report.md")
    print(json.dumps(metrics, indent=2))


def _load_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _case_id(image_paths: str, index: int) -> str:
    for part in Path(image_paths.split(";")[0].strip()).parts:
        if part.startswith("case_"):
            return part
    return f"row_{index:03d}"


if __name__ == "__main__":
    main()

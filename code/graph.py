"""Review pipeline: Claim -> History -> Visual Review -> Judge -> Output Validator.

Runs as a LangGraph StateGraph when langgraph is installed, otherwise as the
same nodes called in sequence (identical results).
"""
from __future__ import annotations

from pathlib import Path
from typing import TypedDict

from code.agents import claim_agent, history_agent, judge_agent, visual_review_agent
from code.schemas.vocab import validate_output
from code.utils.io import resolve_image_paths


class ReviewState(TypedDict, total=False):
    row: dict
    root: Path
    history_rows: list[dict]
    evidence_requirements: list[dict]
    search_dirs: list[Path]
    image_paths: list[Path]
    claim: dict
    history: dict
    visual: dict
    decision: dict
    output: dict


def claim_node(state: ReviewState) -> ReviewState:
    row = state["row"]
    return {
        "claim": claim_agent.run(row["user_claim"], row["claim_object"]),
        "image_paths": resolve_image_paths(state["root"], row["image_paths"], state.get("search_dirs")),
    }


def history_node(state: ReviewState) -> ReviewState:
    return {"history": history_agent.run(state["row"]["user_id"], state["history_rows"])}


def visual_review_node(state: ReviewState) -> ReviewState:
    row = state["row"]
    visual = visual_review_agent.run(row, state["claim"], state["image_paths"], state["evidence_requirements"])
    claim = claim_agent.merge_with_model(state["claim"], visual.get("model_claim"), row["claim_object"])
    claim["object"] = row.get("_object") or row["claim_object"]
    claim["identity_relevant"] = claim_agent.identity_relevant(row["user_claim"])
    return {"visual": visual, "claim": claim}


def judge_node(state: ReviewState) -> ReviewState:
    return {"decision": judge_agent.run(state["claim"], state["visual"], state["history"])}


def output_node(state: ReviewState) -> ReviewState:
    row = {k: v for k, v in state["row"].items() if not k.startswith("_")}
    detected = state["visual"].get("detected_object", "unknown")
    out = validate_output({**row, "claim_object": state["row"].get("_object") or row["claim_object"], **state["decision"]})
    out["claim_object"] = row["claim_object"]  # echo the input value unchanged
    out["detected_object"] = detected if detected != "unknown" else state["row"].get("_object", "")
    return {"output": out}


NODES = [
    ("claim_agent", claim_node),
    ("history_agent", history_node),
    ("visual_review_agent", visual_review_node),
    ("judge_agent", judge_node),
    ("output_validator", output_node),
]


def review_claim(row: dict, root: Path, history_rows: list[dict], evidence_requirements: list[dict],
                 search_dirs: list[Path] | None = None) -> dict:
    state: ReviewState = {"row": row, "root": root, "history_rows": history_rows,
                          "evidence_requirements": evidence_requirements, "search_dirs": search_dirs or []}
    for _, node in NODES:
        state.update(node(state))
    return state["output"]


def build_graph():
    try:
        from langgraph.graph import END, START, StateGraph
    except ImportError:
        return None
    graph = StateGraph(ReviewState)
    for name, node in NODES:
        graph.add_node(name, node)
    names = [name for name, _ in NODES]
    graph.add_edge(START, names[0])
    for left, right in zip(names, names[1:]):
        graph.add_edge(left, right)
    graph.add_edge(names[-1], END)
    return graph.compile()


def fallback_output(row: dict, reason: str) -> dict:
    """Safe row used when a claim cannot be reviewed (API down, quota, bad input)."""
    return validate_output(
        {
            **{k: v for k, v in row.items() if not k.startswith("_")},
            "evidence_standard_met": False,
            "evidence_standard_met_reason": "Automated visual review could not be completed.",
            "risk_flags": "manual_review_required",
            "issue_type": "unknown",
            "object_part": "unknown",
            "claim_status": "not_enough_information",
            "claim_status_justification": f"Routed to manual review: {reason}"[:300],
            "supporting_image_ids": "none",
            "valid_image": False,
            "severity": "unknown",
        }
    )

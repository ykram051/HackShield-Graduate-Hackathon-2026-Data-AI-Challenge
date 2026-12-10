"""Export the decision files requested in RESULTS_EXPECTATIONS.md.

    python -m vericlaim.results [--engine image-evidence-v8] [--output results]

Writes ``example-decision.json`` (CLM-SYN-001), ``synthetic-cases.json`` (every snapshot of the
four supplied cases, compared with ``expected-results.json``), letter drafts and a latency summary.
"""

from __future__ import annotations

import argparse
import json
import statistics
import tempfile
from pathlib import Path
from time import perf_counter

from vericlaim.demo import FIXTURES, run_demo
from vericlaim.engines import DEFAULT_ENGINE, ENGINES
from vericlaim.letters import draft_letter, explanation


RISK = {"low": lambda score: score < 0.3, "high": lambda score: score >= 0.5, "unknown": lambda score: True}


def compact(snapshot):
    decision, store = snapshot["decision"], snapshot["evidence_store"]
    facts = {fact["evidence_id"]: fact for fact in store["evidences"]}
    clause_ids = sorted({facts[ref]["attributes"]["clause_id"] for ref in decision["citations"]
                         if facts[ref]["attributes"].get("kind") == "policy_clause"})
    return {
        "claim_id": decision["claim_id"],
        "decision": decision["decision"],
        "route": decision["route"],
        "fraud_score": decision["fraud_score"],
        "fraud_signals": decision["fraud_signals"],
        "eligible_amount_eur": decision["eligible_amount_eur"],
        "citations": decision["citations"],
        "cited_clauses": clause_ids,
        "confidence": decision["confidence"],
        "needs_human_review": decision["needs_human_review"],
        "review_requests": [request["message"] for request in decision["review_requests"]],
        "explanation": explanation(decision, store),
        "engine": snapshot["engine"],
        "citations_resolved": all(ref in facts for ref in decision["citations"]),
    }


def export(engine, output: Path, repeats=5):
    output.mkdir(parents=True, exist_ok=True)
    timings = []
    for _ in range(repeats):
        with tempfile.TemporaryDirectory() as scratch:
            started = perf_counter()
            cases = run_demo(Path(scratch), engine)
            timings.append((perf_counter() - started) * 1000)
    expected = {item["claim_id"]: item for item in json.loads((FIXTURES / "expected-results.json").read_text("utf-8"))}
    records, agreement = {}, []
    for claim_id, history in cases.items():
        records[claim_id] = [compact(snapshot) for snapshot in history]
        first, label = records[claim_id][0], expected[claim_id]
        agreement.append({
            "claim_id": claim_id,
            "decision": first["decision"] == label["coverage_decision"],
            "route": first["route"] == label["route"],
            "fraud_risk": RISK[label["fraud_risk"]](first["fraud_score"]),
            "required_clauses_cited": set(label["required_citations"]) <= set(first["cited_clauses"]),
        })
    letters = output / "letters"
    letters.mkdir(exist_ok=True)
    for claim_id, history in cases.items():
        for number, snapshot in enumerate(history, 1):
            (letters / f"{claim_id}-snapshot-{number}.md").write_text(
                draft_letter(snapshot["decision"], snapshot["evidence_store"]), encoding="utf-8")
    snapshots = sum(len(history) for history in cases.values())
    summary = {
        "engine": cases["CLM-SYN-001"][0]["engine"],
        "agreement_with_expected_results": agreement,
        "all_expected_fields_match": all(all(v for k, v in row.items() if k != "claim_id") for row in agreement),
        "citations_resolved": all(r["citations_resolved"] for rs in records.values() for r in rs),
        "latency_ms": {"runs": repeats, "snapshots_per_run": snapshots,
                       "mean_per_run": round(statistics.mean(timings), 1),
                       "mean_per_snapshot": round(statistics.mean(timings) / snapshots, 1),
                       "note": "Includes archiving, schema validation and JSON export; local CPU only, no model calls."},
    }
    (output / "example-decision.json").write_text(json.dumps(records["CLM-SYN-001"][0], indent=2, ensure_ascii=False) + "\n",
                                                  encoding="utf-8")
    (output / "synthetic-cases.json").write_text(json.dumps({"summary": summary, "cases": records}, indent=2,
                                                            ensure_ascii=False) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--engine", choices=ENGINES, default=DEFAULT_ENGINE)
    parser.add_argument("--output", type=Path, default=Path("results"))
    args = parser.parse_args()
    print(json.dumps(export(args.engine, args.output), indent=2))


if __name__ == "__main__":
    main()

"""Retest v10 on the same 24 locked cases used to evaluate v8 and v9."""

import argparse
import json
from pathlib import Path
from time import perf_counter

from vericlaim.decision.image_evidence import arbitrate_with_image_evidence
from vericlaim.decision.unverified_view import check_unverified_view
from vericlaim.engines import assess, intake
from vericlaim.image_holdout import POLICY, _digest, score
from vericlaim.image_retest import BASELINE, CANDIDATE
from vericlaim.intake.archive import DocumentArchive
from vericlaim.intake.registered_photo import RegisteredImageHistory
from vericlaim.photo_holdout import SUITE, _verify_lock, run as run_frozen
from vericlaim.pipeline import ROOT


REGISTERED = "image-evidence-v10"
DEFAULT_OUTPUT = Path("data/raw/vericlaim-registered-photo-retest")
RULES = ("src/vericlaim/intake/registered_photo.py", "src/vericlaim/decision/unverified_view.py",
         "src/vericlaim/registered_photo_retest.py")


def _evaluate(cases, output):
    archive = DocumentArchive(output / REGISTERED / "documents")
    clauses = POLICY.read_bytes()
    clause_version = archive.save(clauses)
    clause_text = clauses.decode("utf-8")
    history = RegisteredImageHistory()
    rows = []
    for case in cases:
        started = perf_counter()
        key = case["id"]
        refs = ["estimate.txt", *(item["name"] for item in case["photos"])]
        claim = {"claim_id": f"IMG-{key}", "policy_id": f"POL-IMG-{key}",
                 "incident": {"date": case["incident_date"], "type": case["incident_type"],
                              "description": case["description"]},
                 "estimated_amount_eur": case["declared"], "attachments": refs}
        policy = {"policy_id": claim["policy_id"], "product": "synthetic-image-holdout",
                  "effective_from": case["effective_from"], "effective_to": case["effective_to"],
                  "coverage": case["coverage"], "deductible_eur": case["deductible"]}
        claim_version, policy_version = (archive.save(json.dumps(item, indent=2).encode("utf-8"))
                                         for item in (claim, policy))
        incoming = intake(claim, policy, refs, engine=BASELINE, fixture_dir=output / "fixtures" / key,
                          archive=archive, history=history, claim_version=claim_version, policy_version=policy_version)
        store, decision, _ = assess(incoming, clause_text, engine=BASELINE, clause_version=clause_version)
        revised = check_unverified_view(store)
        if revised is not store:
            store = revised
            decision = arbitrate_with_image_evidence(store)
        decision = {**decision, "engine": REGISTERED}
        elapsed = (perf_counter() - started) * 1000
        ids = {fact["evidence_id"] for fact in store["evidences"]}
        cited = set(decision["citations"]) | {ref for group in ("reasons", "review_requests", "discrepancies")
                                             for item in decision[group] for ref in item["citations"]}
        rows.append({
            "id": key, "observed": {"decision": decision["decision"], "route": decision["route"],
                                    "payout": decision["eligible_amount_eur"]},
            "decision_record": decision, "evidence_store": store, "unresolved_citations": sorted(cited - ids),
            "image_facts": [{"kind": fact["attributes"]["kind"], "ref": fact["source_ref"],
                             "value": fact["attributes"].get("value")}
                            for fact in store["evidences"] if fact["source_type"] == "image"
                            and fact["attributes"]["kind"] != "image_check"],
            "ms": {"total": elapsed}, "error": None,
        })
    return rows


def run(output=DEFAULT_OUTPUT):
    _verify_lock()
    extension = json.loads((SUITE / "image-evidence-v10.lock.json").read_bytes())
    if (extension["parent_lock_sha256"] != _digest(SUITE / "lock.json")
            or extension["candidate"] != REGISTERED
            or extension["rules"] != {name: _digest(ROOT / name) for name in RULES}):
        raise ValueError("v10 retest rules do not match the candidate lock")
    # Keep the frozen predictions and their archives independently reproducible.
    frozen = run_frozen(output)
    cases = json.loads((SUITE / "inputs.json").read_bytes())["cases"]
    rows = _evaluate(cases, output)
    labels = json.loads((SUITE / "labels.json").read_bytes())
    summary = score(rows, labels)
    for row in rows:
        row["reference_rationale"] = labels[row["id"]]["rationale"]
    sources = {**frozen["engines"][CANDIDATE]["version"]["sources"], **extension["rules"]}
    frozen["candidate_lock"] = extension
    frozen["engines"][REGISTERED] = {"version": {"name": REGISTERED, "sources": sources},
                                     "summary": summary, "rows": rows}
    (output / "photo-retest.json").write_text(json.dumps(frozen, indent=2) + "\n", encoding="utf-8")
    return frozen


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    for engine, result in run(cli.parse_args().output)["engines"].items():
        summary = result["summary"]
        print(f"{engine}: {summary['outcome_matches']}/{summary['cases']}; "
              f"missed {summary['missed_reviews']}; escalations {summary['unnecessary_escalations']}; "
              f"citation gaps {summary['unresolved_citations']}")


if __name__ == "__main__":
    main()

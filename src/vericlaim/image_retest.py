"""Compare v8 and the crop-and-view candidate on the locked 24 photo cases."""

import argparse
import json
from pathlib import Path
from time import perf_counter

from vericlaim.decision.image_evidence import arbitrate_with_image_evidence
from vericlaim.decision.photo_view import check_photo_view
from vericlaim.engines import assess, engine_version, intake, new_history
from vericlaim.image_holdout import POLICY, _digest, score
from vericlaim.image_holdout_v8 import FRESH, build_fixtures, verify
from vericlaim.intake.archive import DocumentArchive
from vericlaim.intake.crop_match import CropAwareHistory
from vericlaim.pipeline import ROOT


BASELINE = "image-evidence-v8"
CANDIDATE = "image-evidence-v9"
DEFAULT_OUTPUT = Path("data/raw/vericlaim-image-retest")


def _run_engine(cases, engine, output):
    archive = DocumentArchive(output / "documents")
    policy_bytes = POLICY.read_bytes()
    clause_version = archive.save(policy_bytes)
    clause_text = policy_bytes.decode("utf-8")
    history = CropAwareHistory() if engine == CANDIDATE else new_history(BASELINE)
    rows = []
    for case in cases:
        claim_id = f"IMG-{case['id']}"
        claim = {"claim_id": claim_id, "policy_id": f"POL-{claim_id}",
                 "incident": {"date": case["incident_date"], "type": case["incident_type"],
                              "description": case["description"]},
                 "estimated_amount_eur": case["declared"], "attachments": case["_references"]}
        policy = {"policy_id": claim["policy_id"], "product": "synthetic-image-holdout",
                  "effective_from": case["effective_from"], "effective_to": case["effective_to"],
                  "coverage": case["coverage"], "deductible_eur": case["deductible"]}
        started = perf_counter()
        claim_version, policy_version = (archive.save(json.dumps(item, indent=2).encode("utf-8"))
                                         for item in (claim, policy))
        incoming = intake(claim, policy, case["_references"], engine=BASELINE, fixture_dir=case["_folder"],
                          archive=archive, history=history, claim_version=claim_version, policy_version=policy_version)
        store, decision, _ = assess(incoming, clause_text, engine=BASELINE, clause_version=clause_version)
        if engine == CANDIDATE:
            revised = check_photo_view(store)
            if revised is not store:
                store = revised
                decision = arbitrate_with_image_evidence(store)
            decision = {**decision, "engine": engine}
        elapsed = (perf_counter() - started) * 1000
        ids = {fact["evidence_id"] for fact in store["evidences"]}
        refs = set(decision["citations"]) | {ref for key in ("reasons", "discrepancies", "review_requests")
                                               for item in decision[key] for ref in item["citations"]}
        rows.append({
            "id": case["id"], "observed": {"decision": decision["decision"], "route": decision["route"],
                                           "payout": decision["eligible_amount_eur"]},
            "decision_record": decision, "evidence_store": store, "unresolved_citations": sorted(refs - ids),
            "image_facts": [{"kind": fact["attributes"]["kind"], "ref": fact["source_ref"],
                             "value": fact["attributes"].get("value")}
                            for fact in store["evidences"] if fact["source_type"] == "image"
                            and fact["attributes"]["kind"] != "image_check"],
            "ms": {"total": elapsed}, "error": None,
        })
    return rows


def run(output=DEFAULT_OUTPUT):
    lock = verify(FRESH)
    extension = json.loads((FRESH / "image-evidence-v9.lock.json").read_bytes())
    if extension["parent_lock_sha256"] != _digest(FRESH / "lock.json") or extension["candidate"] != CANDIDATE:
        raise ValueError("photo candidate does not match the parent lock")
    for path, digest in extension["rules"].items():
        if _digest(ROOT / path) != digest:
            raise ValueError(f"{path} differs from the photo candidate lock")
    cases = json.loads((FRESH / "inputs.json").read_bytes())["cases"]
    build_fixtures(cases, output / "fixtures")
    results = {engine: _run_engine(cases, engine, output / engine) for engine in (BASELINE, CANDIDATE)}
    labels = json.loads((FRESH / "labels.json").read_bytes())
    baseline_version = engine_version(BASELINE)
    candidate_version = {"name": CANDIDATE, "sources": {**baseline_version["sources"], **extension["rules"]}}
    report = {"lock": lock, "candidate_lock": extension, "engines": {}}
    for version in (baseline_version, candidate_version):
        rows = results[version["name"]]
        report["engines"][version["name"]] = {"version": version, "summary": score(rows, labels), "rows": rows}
    (output / "photo-retest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    for engine, outcome in run(args.output)["engines"].items():
        summary = outcome["summary"]
        print(f"{engine}: {summary['outcome_matches']}/{summary['cases']}, "
              f"missed reviews {summary['missed_reviews']}, escalations {summary['unnecessary_escalations']}, "
              f"unresolved citations {summary['unresolved_citations']}")


if __name__ == "__main__":
    main()

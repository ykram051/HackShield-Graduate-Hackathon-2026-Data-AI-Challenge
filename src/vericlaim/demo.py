import argparse
import json
from pathlib import Path

from vericlaim.decision.replay import compare_assessments
from vericlaim.intake import replace_estimate
from vericlaim.intake.archive import DocumentArchive
from vericlaim.pipeline import DEFAULT_ENGINE, ENGINES, assess, engine_version, intake as run_intake


FIXTURES = Path(__file__).resolve().parents[2] / "data" / "synthetic-dataset"


def load_intake_cases(directory: Path, archive: DocumentArchive, engine: str = DEFAULT_ENGINE, history=None):
    claims_file, policies_file = directory / "claims.json", directory / "policies.json"
    claims_bytes, policies_bytes = claims_file.read_bytes(), policies_file.read_bytes()
    claims, policies = json.loads(claims_bytes), json.loads(policies_bytes)
    if not isinstance(claims, list) or not isinstance(policies, list) or any(
        not isinstance(record, dict) for record in [*claims, *policies]
    ):
        raise ValueError("synthetic claim and policy files must contain arrays of records")
    claim_ids = [claim.get("claim_id") for claim in claims]
    policy_ids = [policy.get("policy_id") for policy in policies]
    for label, identifiers in (("claim", claim_ids), ("policy", policy_ids)):
        if any(not isinstance(identifier, str) or not identifier.strip() for identifier in identifiers):
            raise ValueError(f"synthetic {label} records must have nonempty IDs")
        if len(identifiers) != len(set(identifiers)):
            raise ValueError(f"synthetic {label} IDs must be unique")
    policy_indices = {policy_id: index for index, policy_id in enumerate(policy_ids)}
    if any(not isinstance(claim.get("policy_id"), str) or claim["policy_id"] not in policy_indices for claim in claims):
        raise ValueError("each synthetic claim must reference an existing policy")
    claim_version, policy_version = archive.save(claims_bytes), archive.save(policies_bytes)
    for index, claim in enumerate(claims):
        policy_index = policy_indices[claim["policy_id"]]
        yield claim, run_intake(
            claim, policies[policy_index], claim["attachments"], engine=engine, fixture_dir=directory,
            claim_ref=f"{claims_file.name}#/{index}", policy_ref=f"{policies_file.name}#/{policy_index}",
            claim_version=claim_version, policy_version=policy_version, archive=archive, history=history,
        )


def _changes(before, after, decisions):
    changes = compare_assessments(before, after)
    left, right = decisions
    changes["outcome"] = {
        key: {"before": left[key], "after": right[key]}
        for key in ("decision", "route", "eligible_amount_eur", "review_requests", "fraud_score")
        if left[key] != right[key]
    }
    return changes


def run_demo(output: Path, engine: str = DEFAULT_ENGINE) -> dict:
    from vericlaim.intake.images import ImageHistory

    version = engine_version(engine)
    archive = DocumentArchive(output / "documents")
    policy_path = FIXTURES / "contracts" / "auto-policy-synthetic.md"
    policy_bytes = policy_path.read_bytes()
    policy_text = policy_bytes.decode("utf-8")
    clause_options = {
        "clause_ref": "contracts/auto-policy-synthetic.md",
        "clause_version": archive.save(policy_bytes),
    }
    cases = {}
    for claim, intake in load_intake_cases(FIXTURES, archive, engine, ImageHistory()):
        store, decision, _ = assess(intake, policy_text, engine=engine, **clause_options)
        history = [{"engine": version, "evidence_store": store, "decision": decision}]
        if claim["claim_id"] == "CLM-SYN-002":
            replacement = replace_estimate(
                claim, "repair-estimate-002.txt", intake, fixture_dir=FIXTURES / "uploads", archive=archive
            )
            updated, after, _ = assess(replacement, policy_text, engine=engine, **clause_options)
            history.append({"engine": version, "evidence_store": updated, "decision": after,
                            "changes": _changes(store, updated, (decision, after))})
        if claim["claim_id"] == "CLM-SYN-003":
            estimate_date = next(fact for fact in intake["evidences"] if fact["attributes"]["kind"] == "estimate_date")
            updated, after, _ = assess(intake, policy_text, engine=engine,
                                       earlier_estimate_id=estimate_date["evidence_id"], **clause_options)
            history.append({"engine": version, "evidence_store": updated, "decision": after,
                            "changes": _changes(store, updated, (decision, after))})
        cases[claim["claim_id"]] = history
    (output / "assessments.json").write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")
    return cases


def main():
    parser = argparse.ArgumentParser(description="Run the local VeriClaim synthetic case replay.")
    parser.add_argument("--output", type=Path, default=Path("data/raw/vericlaim-demo"))
    parser.add_argument("--engine", choices=ENGINES, default=DEFAULT_ENGINE,
                        help="Frozen engine version recorded with every snapshot (default: %(default)s).")
    args = parser.parse_args()
    cases = run_demo(args.output, args.engine)
    for claim_id, history in cases.items():
        for index, assessment in enumerate(history, 1):
            outcome = assessment["decision"]
            print(f"{claim_id} snapshot {index}: {outcome['decision']} / {outcome['route']}"
                  f" / fraud {outcome['fraud_score']}", end="")
            if outcome["eligible_amount_eur"] is not None:
                print(f" / EUR {outcome['eligible_amount_eur']}", end="")
            print()
            for request in outcome["review_requests"]:
                print(f"  {request['message']}")
    print(f"Evidence, decisions, and reassessment changes: {args.output / 'assessments.json'}")


if __name__ == "__main__":
    main()

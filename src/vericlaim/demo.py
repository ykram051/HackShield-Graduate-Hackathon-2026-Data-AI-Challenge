import argparse
import json
from pathlib import Path

from vericlaim.decision.arbiter import arbitrate
from vericlaim.decision.checks import enrich_evidence_store
from vericlaim.decision.replay import compare_assessments
from vericlaim.intake import build_evidence_store, replace_estimate
from vericlaim.intake.archive import DocumentArchive


FIXTURES = Path(__file__).resolve().parents[2] / "data" / "synthetic-dataset"


def load_intake_cases(directory: Path, archive: DocumentArchive):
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
        yield claim, build_evidence_store(
            claim, policies[policy_index], claim["attachments"], fixture_dir=directory,
            claim_ref=f"{claims_file.name}#/{index}", policy_ref=f"{policies_file.name}#/{policy_index}",
            claim_version=claim_version, policy_version=policy_version, archive=archive,
        )


def run_demo(output: Path) -> dict:
    archive = DocumentArchive(output / "documents")
    policy_path = FIXTURES / "contracts" / "auto-policy-synthetic.md"
    policy_bytes = policy_path.read_bytes()
    policy_text = policy_bytes.decode("utf-8")
    clause_options = {
        "clause_ref": "contracts/auto-policy-synthetic.md",
        "clause_version": archive.save(policy_bytes),
    }
    cases = {}
    for claim, intake in load_intake_cases(FIXTURES, archive):
        store = enrich_evidence_store(intake, policy_text, **clause_options)
        history = [{"evidence_store": store, "decision": arbitrate(store)}]
        if claim["claim_id"] == "CLM-SYN-002":
            replacement = replace_estimate(
                claim, "repair-estimate-002.txt", intake, fixture_dir=FIXTURES / "uploads", archive=archive
            )
            updated = enrich_evidence_store(replacement, policy_text, **clause_options)
            history.append({"evidence_store": updated, "decision": arbitrate(updated),
                            "changes": compare_assessments(store, updated)})
        if claim["claim_id"] == "CLM-SYN-003":
            estimate_date = next(fact for fact in intake["evidences"] if fact["attributes"]["kind"] == "estimate_date")
            updated = enrich_evidence_store(
                intake, policy_text, earlier_estimate_id=estimate_date["evidence_id"], **clause_options
            )
            history.append({"evidence_store": updated, "decision": arbitrate(updated),
                            "changes": compare_assessments(store, updated)})
        cases[claim["claim_id"]] = history
    (output / "assessments.json").write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")
    return cases


def main():
    parser = argparse.ArgumentParser(description="Run the local VeriClaim synthetic case replay.")
    parser.add_argument("--output", type=Path, default=Path("data/raw/vericlaim-demo"))
    args = parser.parse_args()
    cases = run_demo(args.output)
    for claim_id, history in cases.items():
        for index, assessment in enumerate(history, 1):
            outcome = assessment["decision"]
            print(f"{claim_id} snapshot {index}: {outcome['decision']} / {outcome['route']}", end="")
            if outcome["eligible_amount_eur"] is not None:
                print(f" / EUR {outcome['eligible_amount_eur']}", end="")
            print()
            for request in outcome["review_requests"]:
                print(f"  {request['message']}")
    print(f"Evidence, decisions, and reassessment changes: {args.output / 'assessments.json'}")


if __name__ == "__main__":
    main()

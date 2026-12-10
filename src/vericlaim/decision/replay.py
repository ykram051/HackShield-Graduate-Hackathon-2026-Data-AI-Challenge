from .arbiter import arbitrate


def compare_assessments(before: dict, after: dict, *, decisions=None) -> dict:
    """Compare two enriched EvidenceStores for the same claim."""
    left, right = decisions if decisions is not None else (arbitrate(before), arbitrate(after))
    if left["claim_id"] != right["claim_id"]:
        raise ValueError("replay requires snapshots of the same claim")

    def change(old, new):
        return {
            "added": [item for key, item in new.items() if key not in old],
            "removed": [item for key, item in old.items() if key not in new],
            "changed": [
                {"before": item, "after": new[key]} for key, item in old.items()
                if key in new and item != new[key]
            ],
        }

    def facts(store):
        return {
            fact["evidence_id"]: fact for fact in store["evidences"]
            if fact.get("attributes", {}).get("kind") not in ("decision_check", "image_check")
        }

    def checks(store):
        return {
            fact["attributes"]["code"]: fact for fact in store["evidences"]
            if fact.get("attributes", {}).get("kind") in ("decision_check", "image_check")
        }

    return {
        "claim_id": left["claim_id"],
        "facts": change(facts(before), facts(after)),
        "checks": change(checks(before), checks(after)),
        "discrepancies": change(
            {item["code"]: item for item in left["discrepancies"]},
            {item["code"]: item for item in right["discrepancies"]},
        ),
        "citations": {
            "added": [ref for ref in right["citations"] if ref not in left["citations"]],
            "removed": [ref for ref in left["citations"] if ref not in right["citations"]],
        },
        "outcome": {
            key: {"before": left[key], "after": right[key]}
            for key in ("decision", "route", "eligible_amount_eur", "review_requests", "fraud_score")
            if left[key] != right[key]
        },
    }

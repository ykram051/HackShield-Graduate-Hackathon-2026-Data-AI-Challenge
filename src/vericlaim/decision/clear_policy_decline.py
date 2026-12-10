"""Opt-in decline for a cited and unambiguous collision-coverage limitation."""

from datetime import date

from .arbiter import arbitrate
from .checks import explicitly_without_collision


_KNOWN_COVERAGE = {"collision_damage", "theft", "glass", "third_party_liability"}


def arbitrate_with_clear_decline(store):
    """Apply the frozen arbiter first, then resolve a sole clear C-01 blocker."""
    decision = arbitrate(store)
    if (decision["route"] != "human_review" or decision["fraud_signals"] or decision["fraud_score"]
            or decision["discrepancies"] or store["consistency"]["issues"] != ["collision_coverage"]
            or len(decision["reasons"]) != 1):
        return decision
    reason = decision["reasons"][0]
    if (reason["code"], reason["clause_id"], reason["status"]) != ("collision_coverage", "C-01", "unmet"):
        return decision
    facts = store["evidences"]
    if any(fact["attributes"].get("kind") == "reviewer_finding" for fact in facts):
        return decision
    cited = set(reason["citations"])

    def one(kind):
        matches = [fact for fact in facts if fact["attributes"].get("kind") == kind]
        return matches[0] if len(matches) == 1 else None

    incident, start, end, incident_type, description, claim_policy, policy = (
        one(kind) for kind in ("incident_date", "policy_effective_from", "policy_effective_to", "incident_type",
                               "incident_description", "claim_policy_id", "policy_id")
    )
    coverage = [fact for fact in facts if fact["attributes"].get("kind") == "policy_coverage"]
    form_facts = [incident, incident_type, description, claim_policy]
    policy_facts = [start, end, policy, *coverage]
    if not coverage or not all([*form_facts, *policy_facts]):
        return decision
    supporting = [incident, start, end, incident_type, description, *coverage]
    if any(fact["evidence_id"] not in cited for fact in supporting):
        return decision

    for group, category in ((form_facts, "form"), (policy_facts, "contract")):
        versions = {fact["attributes"].get("document_version") for fact in group}
        if len(versions) != 1 or not next(iter(versions)) or any(fact["source_type"] != category for fact in group):
            return decision

    def value(fact):
        return fact["attributes"].get("value")

    if (not isinstance(value(policy), str) or not value(policy).strip() or value(policy) != value(claim_policy)
            or value(incident_type) != "collision" or not isinstance(value(description), str)
            or not value(description).strip() or explicitly_without_collision(value(description))):
        return decision
    try:
        occurred, begins, ends = (date.fromisoformat(value(fact)) for fact in (incident, start, end))
    except (TypeError, ValueError):
        return decision
    coverages = [value(fact) for fact in coverage]
    if begins > ends or any(not isinstance(item, str) or item not in _KNOWN_COVERAGE for item in coverages):
        return decision
    if not begins <= occurred <= ends:
        classification = "outside_policy_term"
        message = f"The documented incident date {occurred} falls outside the cited policy term {begins} to {ends}."
    elif "collision_damage" not in coverages:
        classification = "collision_coverage_absent"
        message = f"The cited policy lists {', '.join(coverages)} and provides no collision coverage."
    else:
        return decision
    citations = list(dict.fromkeys([*reason["citations"], claim_policy["evidence_id"], policy["evidence_id"]]))
    return {
        **decision,
        "decision": "not_covered",
        "route": "automatic",
        "confidence": 1.0,
        "needs_human_review": False,
        "reasons": [{**reason, "message": message, "classification": classification, "citations": citations}],
        "citations": citations,
        "review_requests": [],
    }

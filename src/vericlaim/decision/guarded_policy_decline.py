"""Route explicit uncertainty in the claim narrative to a coverage reviewer."""

import re

from .clear_policy_decline import arbitrate_with_clear_decline


_DATE = re.compile(
    r"\b(?:accident|incident|loss) date (?:is )?(?:disputed|uncertain|unconfirmed|contested)\b"
    r"|(?<!no )(?<!not )\b(?:disputed|uncertain|unconfirmed|contested) (?:accident|incident|loss) date\b"
)
_SCHEDULE = re.compile(
    r"\b(?:policy|coverage|supplied|current) (?:schedule|record) (?:may be|is|appears) incomplete\b"
    r"|(?<!no )(?<!without )(?<!not a )\b(?:possible|pending|unverified) (?:collision )?endorsement\b"
)
_GUARDS = (
    (_DATE, "incident_date_disputed_in_narrative", "The claim narrative flags uncertainty about the accident date.",
     "Reconcile the accident date with the competing accounts before applying the policy term."),
    (_SCHEDULE, "policy_schedule_uncertain_in_narrative",
     "The claim narrative flags a potentially incomplete policy schedule or endorsement.",
     "Obtain and verify the complete policy schedule and any applicable endorsements."),
)


def arbitrate_with_review_guards(store):
    decision = arbitrate_with_clear_decline(store)
    if decision["route"] != "automatic":
        return decision
    coverage = next((reason for reason in decision["reasons"] if reason["code"] == "collision_coverage"), None)
    if coverage is None:
        return decision
    narrative = next((fact for fact in store["evidences"] if fact["evidence_id"] in coverage["citations"]
                      and fact["attributes"].get("kind") == "incident_description"), None)
    if narrative is None:
        return decision
    description = " ".join(narrative["attributes"]["value"].casefold().split())
    reasons, requests = [], []
    for pattern, classification, message, request in _GUARDS:
        if pattern.search(description):
            reasons.append({**coverage, "status": "conflicting", "message": message, "classification": classification})
            requests.append({"message": request, "checks": [classification], "citations": coverage["citations"].copy()})
    if not requests:
        return decision
    return {
        **decision,
        "decision": "undetermined",
        "route": "human_review",
        "eligible_amount_eur": None,
        "confidence": 0.5,
        "needs_human_review": True,
        "reasons": reasons,
        "citations": coverage["citations"].copy(),
        "review_requests": requests,
    }

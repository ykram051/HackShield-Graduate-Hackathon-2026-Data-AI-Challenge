"""Escalate explicit competing incident accounts and unavailable policy riders."""

import re

from .guarded_policy_decline import arbitrate_with_review_guards


_WITNESSES = re.compile(
    r"\b(?:one witness|one account)\b[^.!?]{1,120}\b(?:another|the other)\b[^.!?]{1,120}"
)
_DATE = re.compile(
    r"\b(january|february|march|april|may|june|july|august|september|october|november|december)"
    r" (0?[1-9]|[12]\d|3[01])\b"
)
_UNCONFIRMED = re.compile(r"\b(?:has yet to be confirmed|(?:has |is )?not (?:yet )?confirmed|remains unresolved)\b")
_MISSING_RIDER = re.compile(
    r"\b(?:rider|endorsement)\s+(?:has yet to be|(?:was|is|has been) not|has not been|is yet to be)"
    r"\s+(?:supplied|provided|received|verified)\b"
)
_COLLISION_RIDER = re.compile(r"\b(?:rider|endorsement)\b[^.!?]{0,60}\bcollision (?:cover(?:age)?|protection)\b")


def arbitrate_with_competing_coverage_facts(store):
    decision = arbitrate_with_review_guards(store)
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
    accounts = _WITNESSES.search(description)
    dates = {(month, int(day)) for month, day in _DATE.findall(accounts[0])} if accounts else set()
    findings = []
    if len(dates) > 1 and _UNCONFIRMED.search(description):
        findings.append(("incident_date_disputed_in_narrative", "conflicting",
                         "The claim describes competing accounts with different incident dates.",
                         "Reconcile the accident date with the competing accounts before applying the policy term."))
    if _COLLISION_RIDER.search(description) and _MISSING_RIDER.search(description):
        findings.append(("policy_schedule_uncertain_in_narrative", "missing",
                         "The claim describes a collision rider that has yet to be verified.",
                         "Obtain and verify the complete policy schedule and the reported collision rider."))
    if not findings:
        return decision
    citations = coverage["citations"]
    return {
        **decision,
        "decision": "undetermined",
        "route": "human_review",
        "eligible_amount_eur": None,
        "confidence": 0.5,
        "needs_human_review": True,
        "reasons": [{**coverage, "status": status, "message": message, "classification": code}
                    for code, status, message, _ in findings],
        "citations": citations.copy(),
        "review_requests": [{"message": request, "checks": [code], "citations": citations.copy()}
                            for code, _, _, request in findings],
    }

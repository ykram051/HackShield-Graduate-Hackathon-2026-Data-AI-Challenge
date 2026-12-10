"""Route unresolved coverage facts using the cited incident narrative."""

from calendar import month_name
from datetime import date
import re

from .clear_policy_decline import arbitrate_with_clear_decline
from .competing_coverage_facts import arbitrate_with_competing_coverage_facts


_DATE_CODE = "incident_date_disputed_in_narrative"
_POLICY_CODE = "policy_schedule_uncertain_in_narrative"
_MONTHS = {name.casefold(): number for number, name in enumerate(month_name) if name}
_DATES = re.compile(
    r"\b(?:(?P<iso>\d{4}-\d{2}-\d{2})|(?P<day>\d{1,2})/(?P<month>\d{1,2})/(?P<year>\d{4})|"
    r"(?P<name>" + "|".join(_MONTHS) + r") (?P<md>\d{1,2})(?:,? (?P<my>\d{4}))?)\b"
)
_DATE_CONFLICT = re.compile(
    r"\b(?:file remains open on which (?:entry|date) is correct|(?:records|accounts|timestamps) disagree|"
    r"(?:accident|incident|loss) date[^.!?]{0,45}\bis provisional)\b"
)
_BOUNDARY = re.compile(
    r"\b(?:before or (?:just )?after|either side of)\b[^.!?]{0,90}\b(?:start of coverage|policy inception|policy start)\b"
)
_DATE_RESOLUTION = re.compile(
    r"\b(?:police|investigator)\b(?: (?:has|have|since|now|explicitly)){0,4}"
    r" (?:confirmed|resolved)\b[^.!?]{0,55}"
)
_RIDER = re.compile(r"\b(?:rider|endorsement|amendment|addendum|provision)\b")
_COLLISION = re.compile(r"\bcollision\b")
_MISSING = re.compile(
    r"\b(?:still need|(?:has|have) not (?:sent|provided|supplied|received)|(?:is|remains) outstanding|"
    r"has yet to be (?:supplied|provided|received|verified)|(?:schedule|wording) is unavailable)\b"
)
_REJECTED = re.compile(r"\b(?:withdrawn before issuance|formally rejected|never issued)\b")


def _dates(text, year):
    values = set()
    for match in _DATES.finditer(text):
        try:
            if match["iso"]:
                values.add(date.fromisoformat(match["iso"]))
            elif match["name"]:
                values.add(date(int(match["my"] or year), _MONTHS[match["name"]], int(match["md"])))
            else:
                values.add(date(int(match["year"]), int(match["month"]), int(match["day"])))
        except ValueError:
            continue
    return values


def arbitrate_with_narrative_review(store):
    previous = arbitrate_with_competing_coverage_facts(store)
    inherited = {reason.get("classification") for reason in previous["reasons"]} & {_DATE_CODE, _POLICY_CODE}
    base = arbitrate_with_clear_decline(store) if inherited else previous
    if base["route"] != "automatic":
        return base
    coverage = next((reason for reason in base["reasons"] if reason["code"] == "collision_coverage"), None)
    if coverage is None:
        return previous
    facts = {fact["attributes"]["kind"]: fact["attributes"]["value"] for fact in store["evidences"]
             if fact["evidence_id"] in coverage["citations"] and "value" in fact["attributes"]}
    declared = date.fromisoformat(facts["incident_date"])
    description = " ".join(facts.get("incident_description", "").casefold().split())
    clauses = re.split(r"(?<=[.!?])\s+", description)
    resolved_dates = set().union(*(_dates(match[0], declared.year)
                                  for match in _DATE_RESOLUTION.finditer(description)))
    date_issue = (_DATE_CODE in inherited or _BOUNDARY.search(description)
                  or (_DATE_CONFLICT.search(description) and len(_dates(description, declared.year)) > 1))
    rider_sentences = [sentence for sentence in clauses if _RIDER.search(sentence) and _COLLISION.search(sentence)]
    active_riders = [sentence for sentence in rider_sentences if not _REJECTED.search(sentence)]
    rider_issue = _POLICY_CODE in inherited or (active_riders and _MISSING.search(description))
    findings = []
    if (date_issue or resolved_dates) and resolved_dates != {declared}:
        findings.append((_DATE_CODE, "conflicting",
                         "The cited narrative leaves the incident date unresolved or contradicts the form date.",
                         "Reconcile the incident date with the cited accounts before applying the policy term."))
    if rider_issue and (active_riders or not rider_sentences):
        findings.append((_POLICY_CODE, "missing",
                         "The cited narrative indicates that the collision schedule or amendment may be unavailable.",
                         "Obtain and verify the complete policy schedule and any applicable collision rider or amendment."))
    if not findings:
        return base
    citations = coverage["citations"]
    return {
        **base,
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

from datetime import date
from decimal import Decimal, localcontext

from vericlaim.decision.checks import ROUNDING_TOLERANCE, explicitly_without_collision
from vericlaim.evidence_store import validate_evidence_store


_CHECK_CLAUSES = {
    "collision_coverage": "C-01", "damage_location": "C-01", "mechanical_exclusion": "C-02",
    "repair_evidence": "C-03", "estimate_date_alignment": "C-04", "estimate_amount_alignment": "C-04",
    "deductible_inputs": "C-05",
}
_ESTIMATE_INPUTS = {"estimate_amount", "estimate_date", "estimate_currency"}


def arbitrate(store: dict) -> dict:
    """Route a validated, enriched EvidenceStore using its cited checks only."""
    validate_evidence_store(store)
    facts = {fact["evidence_id"]: fact for fact in store["evidences"]}
    checks = {}
    for fact in facts.values():
        attributes = fact.get("attributes", {})
        kind = attributes.get("kind")
        if kind not in ("decision_check", "reviewer_finding"):
            continue
        citations = attributes.get("citations")
        if not isinstance(citations, list) or not citations or any(
            not isinstance(ref, str) or ref not in facts
            or facts[ref].get("attributes", {}).get("kind") in (
                ("decision_check", "reviewer_finding") if kind == "reviewer_finding" else ("decision_check",)
            )
            for ref in citations
        ) or len(citations) != len(set(citations)):
            raise ValueError(f"citation_invalid: {fact['evidence_id']}")
        if kind == "reviewer_finding":
            continue
        code, status = attributes.get("code"), attributes.get("status")
        if not isinstance(code, str) or code not in _CHECK_CLAUSES or code in checks or status not in ("met", "unmet", "missing", "conflicting"):
            raise ValueError("invalid or duplicate decision check")
        if attributes.get("request") is not None and not isinstance(attributes["request"], str):
            raise ValueError("invalid decision check request")
        cited_clauses = [
            item.get("clause_id") for ref in citations
            if (item := facts[ref].get("attributes", {})).get("kind") == "policy_clause"
        ]
        if cited_clauses != [_CHECK_CLAUSES[code]] or attributes.get("clause_id") != _CHECK_CLAUSES[code]:
            raise ValueError(f"citation_invalid: {code} requires its policy clause evidence")
        checks[code] = fact

    def summary(fact):
        attrs = fact["attributes"]
        return {
            "code": attrs["code"],
            "status": attrs["status"],
            "message": fact["claim"],
            "citations": attrs["citations"].copy(),
            "clause_id": attrs["clause_id"],
            "classification": attrs.get("classification"),
        }

    def cited_inputs(check, kinds):
        cited = [
            item
            for ref in check["attributes"]["citations"]
            if (item := facts[ref].get("attributes", {})).get("kind") in kinds
        ]
        if {item["kind"] for item in cited} != kinds or len(cited) != len(kinds) or any("value" not in item for item in cited):
            raise ValueError(f"citation_invalid: {check['attributes']['code']} requires one fact per supporting field")
        return {item["kind"]: item for item in cited}

    def payment(check, repair_check, incident_fact):
        inputs = cited_inputs(check, {"estimate_amount", "estimate_currency", "policy_deductible_eur"})
        repair = cited_inputs(repair_check, _ESTIMATE_INPUTS | {"incident_description"})
        if inputs["estimate_currency"]["value"] != "EUR" or any(
            repair[kind] is not inputs[kind] for kind in ("estimate_amount", "estimate_currency")
        ):
            raise ValueError("citation_invalid: payment must use the same EUR estimate as repair verification")
        versions = {item.get("document_version") or item.get("document_sha256")
                    for kind, item in repair.items() if kind in _ESTIMATE_INPUTS}
        if len(versions) != 1 or not next(iter(versions)):
            raise ValueError("citation_invalid: estimate fields must share document provenance")
        if any(repair[kind].get("review_confirmed") for kind in _ESTIMATE_INPUTS):
            confirmation = cited_inputs(repair_check, {"estimate_confirmation"})["estimate_confirmation"]
            reviewed = confirmation["value"]
            if confirmation.get("confirmed_document_version") not in versions or not isinstance(reviewed, dict) or any(
                not repair[kind].get("review_confirmed")
                or reviewed.get(kind) != {"value": repair[kind]["value"], "page": repair[kind].get("page")}
                for kind in _ESTIMATE_INPUTS
            ):
                raise ValueError("citation_invalid: scan fields must match the cited reviewer confirmation")
        values = [inputs[kind]["value"] for kind in ("estimate_amount", "policy_deductible_eur")]
        if any(type(value) not in (int, float) or value < 0 for value in values):
            raise ValueError("citation_invalid: payment requires nonnegative numeric amounts")
        dates = cited_inputs(checks["estimate_date_alignment"], {"estimate_date", "incident_date"})
        amounts = cited_inputs(checks["estimate_amount_alignment"],
                               {"form_amount_eur", "estimate_amount", "estimate_currency"})
        try:
            valid_date = date.fromisoformat(dates["estimate_date"]["value"]) >= date.fromisoformat(dates["incident_date"]["value"])
        except (ValueError, TypeError) as exc:
            raise ValueError("citation_invalid: invalid estimate or incident date") from exc
        declared = amounts["form_amount_eur"]["value"]
        if (not valid_date or dates["estimate_date"] is not repair["estimate_date"]
                or dates["incident_date"] is not incident_fact
                or any(amounts[kind] is not repair[kind] for kind in ("estimate_amount", "estimate_currency"))
                or type(declared) not in (int, float) or declared < 0):
            raise ValueError("citation_invalid: estimate alignment checks must cite the assessed claim and repair facts")
        estimate, deductible = (Decimal(str(value)) for value in values)
        declared = Decimal(str(declared))
        with localcontext() as context:
            money = (estimate, deductible, declared)
            context.prec = max(28, max(number.adjusted() for number in money)
                               - min(number.as_tuple().exponent for number in money) + 2)
            if abs(declared - estimate) > ROUNDING_TOLERANCE:
                raise ValueError("citation_invalid: the cited declared and estimate amounts require review")
            result = max(Decimal(0), estimate - deductible)
        return int(result) if result == result.to_integral_value() else float(result)

    exclusion = checks.get("mechanical_exclusion")
    needed = ("collision_coverage", "repair_evidence", "deductible_inputs")
    if exclusion is not None and len(checks) != 1:
        raise ValueError("enriched EvidenceStore mixes exclusion and collision checks")
    if exclusion is None and any(code not in checks for code in needed):
        raise ValueError("enriched EvidenceStore is missing core decision checks")
    if exclusion is None and checks["repair_evidence"]["attributes"]["status"] == "met" and any(
        code not in checks for code in ("estimate_date_alignment", "estimate_amount_alignment")
    ):
        raise ValueError("enriched EvidenceStore is missing estimate consistency checks")

    conflicts = [fact for fact in checks.values() if fact["attributes"]["status"] == "conflicting"]
    fraud_conflicts = [fact for fact in conflicts if fact["attributes"]["clause_id"] == "C-04"
                       and not fact["attributes"].get("provisional", False)]
    blockers = [fact for fact in checks.values() if fact["attributes"]["status"] != "met"
                and not (fact["attributes"]["code"] == "damage_location" and fact["attributes"]["status"] == "missing")]
    eligible = None
    if exclusion and exclusion["attributes"]["status"] == "met":
        basis = cited_inputs(exclusion, {"incident_type", "incident_description"})
        if basis["incident_type"]["value"] != "mechanical_failure" or not explicitly_without_collision(basis["incident_description"]["value"]):
            raise ValueError("citation_invalid: source facts do not establish the mechanical exclusion")
        decision, route, reasons = "not_covered", "automatic", [exclusion]
    elif fraud_conflicts:
        decision, route, reasons = "undetermined", "fraud_review", [checks["collision_coverage"], *blockers]
    elif blockers:
        decision, route, reasons = "undetermined", "human_review", blockers
    else:
        if store["consistency"]["issues"]:
            raise ValueError("invalid_store: automatic payment requires resolved intake issues")
        collision = checks["collision_coverage"]
        basis = cited_inputs(collision, {"incident_type", "incident_description", "incident_date",
                                         "policy_effective_from", "policy_effective_to"})
        coverage = [facts[ref].get("attributes", {}) for ref in collision["attributes"]["citations"]]
        try:
            incident, start, end = (date.fromisoformat(basis[kind]["value"]) for kind in (
                "incident_date", "policy_effective_from", "policy_effective_to"
            ))
        except (ValueError, TypeError) as exc:
            raise ValueError("citation_invalid: invalid incident or policy date") from exc
        if (basis["incident_type"]["value"] != "collision" or not start <= incident <= end
                or not isinstance(basis["incident_description"]["value"], str)
                or not basis["incident_description"]["value"].strip()
                or explicitly_without_collision(basis["incident_description"]["value"])
                or not any(item.get("kind") == "policy_coverage" and item.get("value") == "collision_damage" for item in coverage)):
            raise ValueError("citation_invalid: source facts do not establish collision coverage")
        decision, route, reasons = "covered", "automatic", [
            checks[code] for code in (*needed, "damage_location") if code in checks
        ]
        eligible = payment(checks["deductible_inputs"], checks["repair_evidence"], basis["incident_date"])

    review_requests = []
    requests_by_message = {}
    # Check order puts document identity before amount reconciliation.
    for check in blockers if route != "automatic" else ():
        attrs = check["attributes"]
        message = attrs.get("request")
        if not message:
            continue
        if message not in requests_by_message:
            request = {"message": message, "checks": [], "citations": []}
            review_requests.append(request)
            requests_by_message[message] = request
        request = requests_by_message[message]
        request["checks"].append(attrs["code"])
        request["citations"] = list(dict.fromkeys(request["citations"] + attrs["citations"]))

    reasons = [summary(fact) for fact in reasons]
    discrepancies = [
        {**summary(fact), "related_group": fact["attributes"].get("related_group"),
         "provisional": fact["attributes"].get("provisional", False)}
        for fact in conflicts
    ]
    return {
        "claim_id": store["claim_id"],
        "decision": decision,
        "route": route,
        "eligible_amount_eur": eligible,
        "fraud_score": store["fraud"]["score"],
        "fraud_signals": store["fraud"]["signals"].copy(),
        "fraud_groups": store["fraud"].get("groups", []),
        "fraud_rationale": store["fraud"].get("rationale", ""),
        "confidence": 1.0 if route == "automatic" else 0.5,
        "needs_human_review": route != "automatic",
        "reasons": reasons,
        "citations": list(dict.fromkeys(ref for reason in reasons for ref in reason["citations"])),
        "discrepancies": discrepancies,
        "review_requests": review_requests,
    }

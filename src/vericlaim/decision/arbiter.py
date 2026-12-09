from decimal import Decimal

from vericlaim.evidence_store import validate_evidence_store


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
            not isinstance(ref, str) or ref not in facts or ref == fact["evidence_id"] for ref in citations
        ):
            raise ValueError(f"citation_invalid: {fact['evidence_id']}")
        if kind == "reviewer_finding":
            continue
        code, status = attributes.get("code"), attributes.get("status")
        if not isinstance(code, str) or code in checks or status not in ("met", "unmet", "missing", "conflicting"):
            raise ValueError("invalid or duplicate decision check")
        cited_clauses = [
            item.get("clause_id") for ref in citations
            if (item := facts[ref].get("attributes", {})).get("kind") == "policy_clause"
        ]
        if cited_clauses != [attributes.get("clause_id")] or not cited_clauses[0]:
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

    def payment(check):
        inputs = {
            item["kind"]: item["value"]
            for ref in check["attributes"]["citations"]
            if (item := facts[ref].get("attributes", {})).get("kind") in {
                "estimate_amount", "estimate_currency", "policy_deductible_eur"
            }
        }
        if inputs.keys() != {"estimate_amount", "estimate_currency", "policy_deductible_eur"} or inputs["estimate_currency"] != "EUR":
            raise ValueError("citation_invalid: payment requires the EUR estimate and policy deductible")
        estimate = Decimal(str(inputs["estimate_amount"]))
        deductible = Decimal(str(inputs["policy_deductible_eur"]))
        result = max(Decimal(0), estimate - deductible)
        return int(result) if result == result.to_integral_value() else float(result)

    exclusion = checks.get("mechanical_exclusion")
    needed = ("collision_coverage", "repair_evidence", "deductible_inputs")
    if exclusion is None and any(code not in checks for code in needed):
        raise ValueError("enriched EvidenceStore is missing core decision checks")
    if exclusion is None and checks["repair_evidence"]["attributes"]["status"] == "met" and any(
        code not in checks for code in ("estimate_date_alignment", "estimate_amount_alignment")
    ):
        raise ValueError("enriched EvidenceStore is missing estimate consistency checks")

    conflicts = [fact for fact in checks.values() if fact["attributes"]["status"] == "conflicting"]
    fraud_conflicts = [fact for fact in conflicts if fact["attributes"]["clause_id"] == "C-04"]
    blockers = [fact for fact in checks.values() if fact["attributes"]["status"] != "met"
                and not (fact["attributes"]["code"] == "damage_location" and fact["attributes"]["status"] == "missing")]
    eligible = None
    if exclusion and exclusion["attributes"]["status"] == "met":
        decision, route, reasons = "not_covered", "automatic", [exclusion]
    elif fraud_conflicts:
        decision, route, reasons = "undetermined", "fraud_review", [checks["collision_coverage"], *blockers]
    elif blockers:
        decision, route, reasons = "undetermined", "human_review", blockers
    else:
        decision, route, reasons = "covered", "automatic", [
            checks[code] for code in (*needed, "damage_location") if code in checks
        ]
        eligible = payment(checks["deductible_inputs"])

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

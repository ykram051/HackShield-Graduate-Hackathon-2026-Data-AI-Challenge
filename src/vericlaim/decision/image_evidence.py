"""image-evidence-v7: photo checks layered on the frozen narrative-review-v6 engine.

``enrich_image_checks`` turns the image specialist's facts into cited ``image_check`` facts
(one per check code, each citing exactly one policy clause). ``arbitrate_with_image_evidence``
reads only the enriched EvidenceStore. It keeps every v6 outcome and only adds routing:

* ``image_reuse`` (C-04): the same or a near-identical photo was submitted with an earlier claim;
* ``image_capture_date`` (C-04): EXIF capture date precedes the declared accident;
* ``image_damage_consistency`` (C-01): the photographed damage does not match the declared impact
  area, or the photos of the declared area show no visible damage;
* ``image_readability`` (C-03): every submitted photo is missing or cannot be opened. Readable photos that
  no analyzer understands are recorded but do not block the decision.

Fraud checks route to ``fraud_review`` and raise the explainable score; they never decline a claim.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import date

from vericlaim.evidence_store import validate_evidence_store

from .checks import _damage_status, _derived, _policy_clauses
from .narrative_review import arbitrate_with_narrative_review


ENGINE = "image-evidence-v7"
_CLAUSES = {"image_reuse": "C-04", "image_capture_date": "C-04", "image_damage_consistency": "C-01",
            "image_readability": "C-03"}
FRAUD_WEIGHTS = {"image_reuse": 0.6, "image_capture_date": 0.5}
_STATUSES = {"met", "unmet", "missing", "conflicting"}


def _kind(fact):
    return fact.get("attributes", {}).get("kind")


def enrich_image_checks(store, clause_text, *, clause_ref="auto-policy-synthetic.md", clause_version=None):
    """Add cited image checks to an enriched EvidenceStore. Claims without photos are unchanged."""
    validate_evidence_store(store)
    result = deepcopy(store)
    facts = result["evidences"]
    if any(_kind(fact) == "image_check" for fact in facts):
        raise ValueError("image checks are already present")
    by_kind = {}
    for fact in facts:
        by_kind.setdefault(_kind(fact), []).append(fact)
    photos = by_kind.get("image_file", []) + by_kind.get("image_unreadable", [])
    if not photos:
        return result
    claim_id = result["claim_id"]
    clauses = _policy_clauses(clause_text)
    ids = {fact["evidence_id"] for fact in facts}

    def clause(code):
        title, text, line = clauses[code]
        attrs = {"value": text, "clause_id": code, "title": title}
        if clause_version is not None:
            attrs["document_version"] = clause_version
        evidence = _derived(claim_id, "policy_clause", code, text, attrs, ref=f"{clause_ref}#L{line}")
        if evidence["evidence_id"] not in ids:
            facts.append(evidence)
            ids.add(evidence["evidence_id"])
        return evidence

    def check(code, status, message, cited, request=None):
        citations = list(dict.fromkeys([clause(_CLAUSES[code])["evidence_id"],
                                        *(fact["evidence_id"] for fact in cited if fact)]))
        attrs = {"code": code, "status": status, "citations": citations, "clause_id": _CLAUSES[code],
                 "request": request, "fraud_weight": FRAUD_WEIGHTS.get(code, 0) if status == "conflicting" else 0}
        evidence = _derived(claim_id, "image_check", code, message, attrs, source="image")
        facts.append(evidence)
        ids.add(evidence["evidence_id"])

    one = lambda kind: (by_kind.get(kind) or [None])[0]  # noqa: E731
    incident_date = one("incident_date")

    prior = by_kind.get("image_prior_use", [])
    if prior:
        claims = sorted({fact["attributes"]["value"]["claim_id"] for fact in prior})
        check("image_reuse", "conflicting",
              f"A submitted photo matches a photo already submitted with claim(s) {', '.join(claims)}.", prior,
              request="Verify whether the photo belongs to this accident; it matches a photo from an earlier claim.")

    captured = by_kind.get("image_capture_date", [])
    if captured and incident_date:
        declared = date.fromisoformat(incident_date["attributes"]["value"])
        early = [fact for fact in captured if date.fromisoformat(fact["attributes"]["value"]) < declared]
        if early:
            check("image_capture_date", "conflicting",
                  f"{len(early)} photo(s) were captured before the declared accident date {declared.isoformat()}.",
                  [*early, incident_date],
                  request="Verify when the photos were taken; their capture date precedes the declared accident.")
        else:
            check("image_capture_date", "met", "Photo capture dates are on or after the declared accident date.",
                  [*captured, incident_date])

    damage = by_kind.get("image_damage", [])
    declared_area = one("incident_impact_location") or one("incident_description")
    if damage and declared_area:
        declared_text = declared_area["attributes"]["value"]
        damaged = [fact for fact in damage if fact["attributes"]["value"]["visible"]]
        intact = [fact for fact in damage if not fact["attributes"]["value"]["visible"]]
        statuses = {fact["evidence_id"]: _damage_status(declared_text, fact["attributes"].get("location_text", ""))
                    for fact in damage}
        matching = [fact for fact in damaged if statuses[fact["evidence_id"]] == "met"]
        opposite = [fact for fact in damaged if statuses[fact["evidence_id"]] == "conflicting"]
        intact_declared = [fact for fact in intact if statuses[fact["evidence_id"]] == "met"]
        if matching:
            check("image_damage_consistency", "met", "A photo shows visible damage in the declared impact area.",
                  [declared_area, *matching])
        elif opposite:
            check("image_damage_consistency", "conflicting",
                  "The photographed damage is on a different side of the vehicle than the declared impact.",
                  [declared_area, *opposite],
                  request="Reconcile the declared impact area with the damage visible in the photos.")
        elif intact_declared and not damaged:
            check("image_damage_consistency", "unmet",
                  "The photos of the declared impact area show no visible damage.", [declared_area, *intact_declared],
                  request="Provide photos showing the declared damage, or confirm the damage on inspection.")
        else:
            check("image_damage_consistency", "missing",
                  "The photos do not show the declared impact area in a comparable way.", [declared_area, *damage])

    unreadable = by_kind.get("image_unreadable", [])
    unanalyzed = by_kind.get("image_unanalyzed", [])
    if unreadable and not by_kind.get("image_file"):
        # Every photo is missing or corrupt: the submitted damage evidence cannot be verified.
        check("image_readability", "missing", "No submitted photo could be opened.", unreadable,
              request="Provide readable photos of the damaged area.")
    elif unreadable or unanalyzed:
        # A readable photo that no analyzer understands is a system limitation, not a claimant failure.
        check("image_readability", "met",
              f"{len(unreadable)} photo(s) could not be opened and {len(unanalyzed)} could not be analyzed; "
              "they add no evidence and do not block the decision.", [*unreadable, *unanalyzed])

    validate_evidence_store(result)
    return result


def _validated_image_checks(store):
    facts = {fact["evidence_id"]: fact for fact in store["evidences"]}
    checks = {}
    for fact in facts.values():
        if _kind(fact) != "image_check":
            continue
        attrs = fact["attributes"]
        code, citations = attrs.get("code"), attrs.get("citations")
        if code not in _CLAUSES or code in checks or attrs.get("status") not in _STATUSES:
            raise ValueError("invalid or duplicate image check")
        if (not isinstance(citations, list) or not citations or len(citations) != len(set(citations))
                or any(ref not in facts or _kind(facts[ref]) in ("image_check", "decision_check") for ref in citations)):
            raise ValueError(f"citation_invalid: {fact['evidence_id']}")
        cited_clauses = [facts[ref]["attributes"].get("clause_id") for ref in citations
                         if _kind(facts[ref]) == "policy_clause"]
        if cited_clauses != [_CLAUSES[code]] or attrs.get("clause_id") != _CLAUSES[code]:
            raise ValueError(f"citation_invalid: {code} requires its policy clause evidence")
        if len(citations) < 2:
            raise ValueError(f"citation_invalid: {code} must cite at least one image or claim fact")
        checks[code] = fact
    return checks


def arbitrate_with_image_evidence(store):
    """Route a store enriched by ``enrich_image_checks`` on top of the narrative-review-v6 outcome."""
    base = arbitrate_with_narrative_review(store)
    checks = _validated_image_checks(store)
    result = deepcopy(base)
    result["engine"] = ENGINE
    if not checks:
        return result

    def summary(fact):
        attrs = fact["attributes"]
        return {"code": attrs["code"], "status": attrs["status"], "message": fact["claim"],
                "citations": attrs["citations"].copy(), "clause_id": attrs["clause_id"], "classification": "image"}

    fraud = [fact for fact in checks.values()
             if fact["attributes"]["status"] == "conflicting" and fact["attributes"]["fraud_weight"] > 0]
    review = [fact for fact in checks.values()
              if fact["attributes"]["status"] != "met" and fact not in fraud and fact["attributes"]["request"]]
    met = [fact for fact in checks.values() if fact["attributes"]["status"] == "met"]

    remaining = 1 - base["fraud_score"]
    for fact in fraud:
        remaining *= 1 - fact["attributes"]["fraud_weight"]
    result["fraud_score"] = round(1 - remaining, 4)
    result["fraud_signals"] = base["fraud_signals"] + [fact["attributes"]["code"] for fact in fraud]
    if fraud:
        result["fraud_groups"] = base["fraud_groups"] + [
            {"source": "images", "signals": [fact["attributes"]["code"] for fact in fraud],
             "scored_signals": [fact["attributes"]["code"] for fact in fraud]}]
        result["fraud_rationale"] = (base["fraud_rationale"] + " Photo signals: " + "; ".join(
            f"{fact['attributes']['code']} (weight {fact['attributes']['fraud_weight']})" for fact in fraud)
            + ". Independent groups combine as 1 - product(1 - weight); a signal is not proof of fraud.").strip()
    result["discrepancies"] = base["discrepancies"] + [
        {**summary(fact), "related_group": "images", "provisional": False}
        for fact in checks.values() if fact["attributes"]["status"] == "conflicting"]

    declined = base["decision"] == "not_covered" and base["route"] == "automatic"
    escalate = [*fraud, *review]
    if escalate and not declined:
        route = "fraud_review" if fraud or base["route"] == "fraud_review" else "human_review"
        keep = base["reasons"] if base["route"] != "automatic" else []
        result.update({
            "decision": "undetermined", "route": route, "eligible_amount_eur": None, "confidence": 0.5,
            "needs_human_review": True, "reasons": [*keep, *(summary(fact) for fact in escalate)],
        })
        result["review_requests"] = (base["review_requests"] if base["route"] != "automatic" else []) + [
            {"message": fact["attributes"]["request"], "checks": [fact["attributes"]["code"]],
             "citations": fact["attributes"]["citations"].copy()} for fact in escalate]
    elif result["route"] == "automatic":
        result["reasons"] = base["reasons"] + [summary(fact) for fact in met if fact["attributes"]["code"] != "image_readability"]
    result["citations"] = list(dict.fromkeys(ref for reason in result["reasons"] for ref in reason["citations"]))
    return result

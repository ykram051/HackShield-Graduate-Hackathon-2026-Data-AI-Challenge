import json
import re
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256

from vericlaim.evidence_store import validate_evidence_store


_HEADING = re.compile(r"## Clause (C-[0-9]+) - (.+)")
_NO_COLLISION = re.compile(
    r"\b(?:without (?:an? (?:insured )?)?|no )collision"
    r"(?=\s*(?:[.,;:!?]|$|(?:occurred|took place|was reported)\b))", re.IGNORECASE,
)
_DAMAGE_TERMS = {
    "front": r"\b(?:front|avant)\b",
    "rear": r"\b(?:rear|arrière|arriere)\b",
    "left": r"\b(?:left|gauche)\b",
    "right": r"\b(?:right|droit|droite)\b",
    "side": r"\b(?:side|lateral|latéral|laterale|latérale|lateralement)\b",
}
ROUNDING_TOLERANCE = Decimal("0.01")


def _areas(text):
    clauses = re.split(r"[.,;!?]|\b(?:but|mais)\b", text or "", flags=re.IGNORECASE)
    affirmative = " ".join(part for part in clauses
                           if not re.search(r"\b(?:no|without|not|sans|aucun|aucune|pas de)\b", part, re.IGNORECASE))
    return {area for area, pattern in _DAMAGE_TERMS.items() if re.search(pattern, affirmative, re.IGNORECASE)}


def explicitly_without_collision(description):
    return isinstance(description, str) and bool(_NO_COLLISION.search(description))


def _damage_status(declared, documented):
    first, second = _areas(declared), _areas(documented)
    for axis in ({"front", "rear"}, {"left", "right"}):
        a, b = first & axis, second & axis
        if a and b and not a & b:
            return "conflicting"
    if first & second or ("side" in first and second & {"left", "right"}) or (
        "side" in second and first & {"left", "right"}
    ):
        return "met"
    return "missing"


def _derived(claim_id, kind, key, claim, attributes, *, source="contract", ref=None):
    attributes = {"kind": kind, **attributes}
    identity = json.dumps([claim_id, key, claim, attributes], sort_keys=True, allow_nan=False)
    return {
        "evidence_id": f"ev-{key.lower().replace('_', '-')}-{sha256(identity.encode()).hexdigest()}",
        "source_type": source,
        "source_ref": ref or f"assessment#{key}",
        "claim": claim,
        "confidence": 1,
        "attributes": attributes,
    }


def _policy_clauses(text):
    lines = text.splitlines()
    headings = [(index, match) for index, line in enumerate(lines) if (match := _HEADING.fullmatch(line))]
    clauses = {}
    for position, (index, match) in enumerate(headings):
        code, title = match.groups()
        end = headings[position + 1][0] if position + 1 < len(headings) else len(lines)
        body = "\n".join(lines[index + 1:end]).strip()
        if code in clauses or not body:
            raise ValueError(f"invalid synthetic policy clause {code}")
        clauses[code] = (title, body, index + 1)
    return clauses


def enrich_evidence_store(
    intake: dict,
    clause_text: str,
    *,
    clause_ref: str = "auto-policy-synthetic.md",
    clause_version: str | None = None,
    earlier_estimate_id: str | None = None,
    disputed_fact_ids: tuple[str, ...] = (),
) -> dict:
    """Evaluate synthetic clauses against intake facts and explicit reviewer findings."""
    validate_evidence_store(intake)
    store = deepcopy(intake)
    claim_id = store["claim_id"]
    source = store["evidences"]
    original = list(source)
    by_id = {fact["evidence_id"]: fact for fact in original}
    by_kind = {}
    for fact in original:
        by_kind.setdefault(fact.get("attributes", {}).get("kind"), []).append(fact)
    if "decision_check" in by_kind:
        raise ValueError("enrichment requires an intake snapshot")

    def one(kind):
        matches = by_kind.get(kind, [])
        if len(matches) > 1:
            raise ValueError(f"intake contains multiple {kind} facts")
        return matches[0] if matches else None

    def value(fact):
        return fact["attributes"]["value"] if fact else None

    clauses = _policy_clauses(clause_text)
    retrieved = {}
    checks = []

    def check(code, clause, status, message, facts, *, request=None, group=None, provisional=False,
              classification=None):
        if clause not in retrieved:
            if clause not in clauses:
                raise ValueError(f"synthetic policy is missing {clause}")
            title, text, line = clauses[clause]
            attrs = {"value": text, "clause_id": clause, "title": title}
            if clause_version is not None:
                attrs["document_version"] = clause_version
            retrieved[clause] = _derived(
                claim_id, "policy_clause", clause, text, attrs, ref=f"{clause_ref}#L{line}"
            )
            source.append(retrieved[clause])
        citations = list(dict.fromkeys([
            retrieved[clause]["evidence_id"], *(fact["evidence_id"] for fact in facts if fact),
        ]))
        fields = {
            "code": code, "status": status, "citations": citations, "clause_id": clause,
            "request": request, "related_group": group, "provisional": provisional,
        }
        if classification:
            fields["classification"] = classification
        evidence = _derived(claim_id, "decision_check", code, message, fields)
        checks.append(evidence)
        source.append(evidence)

    incident_date = one("incident_date")
    incident_type = one("incident_type")
    description = one("incident_description")
    estimate_date = one("estimate_date")
    estimate_amount = one("estimate_amount")
    currency = one("estimate_currency")
    form_amount = one("form_amount_eur")
    deductible = one("policy_deductible_eur")
    coverage = by_kind.get("policy_coverage", [])
    start = one("policy_effective_from")
    end = one("policy_effective_to")

    disputed = []
    for evidence_id in dict.fromkeys(disputed_fact_ids):
        if evidence_id not in by_id:
            raise ValueError(f"unknown disputed fact {evidence_id}")
        disputed.append(by_id[evidence_id])
    if disputed:
        dispute = _derived(claim_id, "reviewer_finding", "disputed-facts", "Reviewer disputed source facts.",
                           {"value": "disputed", "citations": [fact["evidence_id"] for fact in disputed]},
                           source="form", ref="review#disputed-facts")
        source.append(dispute)
    else:
        dispute = None

    earlier = None
    if earlier_estimate_id is not None:
        if estimate_date is None or earlier_estimate_id != estimate_date["evidence_id"]:
            raise ValueError("earlier-incident finding must cite the current estimate date evidence")
        earlier = _derived(
            claim_id, "reviewer_finding", "earlier-estimate", "Reviewer confirmed the estimate belongs to an earlier incident.",
            {"value": "earlier_incident", "citations": [earlier_estimate_id]},
            source="form", ref="review#earlier-estimate",
        )
        source.append(earlier)

    exclusion_facts = [incident_type, description]
    if value(incident_type) == "mechanical_failure":
        exclusion_disputed = any(fact in disputed for fact in exclusion_facts)
        supported = explicitly_without_collision(value(description))
        if exclusion_disputed:
            check("mechanical_exclusion", "C-02", "conflicting", "The evidence for a mechanical failure without collision is disputed.",
                  [*exclusion_facts, dispute], request="Confirm whether a collision caused the mechanical failure.")
        elif supported:
            check("mechanical_exclusion", "C-02", "met", "The form reports mechanical failure without a collision.",
                  exclusion_facts)
        else:
            check("mechanical_exclusion", "C-02", "missing", "The form has not established whether a collision contributed.",
                  exclusion_facts, request="Confirm whether a collision caused the mechanical failure.")
    else:
        collision_facts = [incident_type, description, incident_date, start, end, *coverage]
        has_terms = all((incident_date, start, end, incident_type, description, coverage))
        collision_supported = (
            has_terms
            and value(incident_type) == "collision"
            and not explicitly_without_collision(value(description))
            and value(start) <= value(incident_date) <= value(end)
            and any(value(fact) == "collision_damage" for fact in coverage)
        )
        collision_disputed = any(fact in disputed for fact in collision_facts)
        if collision_disputed:
            check("collision_coverage", "C-01", "conflicting", "A fact supporting collision coverage is disputed.",
                  [*collision_facts, dispute], request="Verify the disputed collision or policy facts.")
        elif collision_supported:
            check("collision_coverage", "C-01", "met", "The form reports a collision within the period of collision coverage.",
                  collision_facts)
        else:
            check("collision_coverage", "C-01", "unmet" if has_terms else "missing",
                  "The claim and policy do not establish collision coverage.", collision_facts,
                  request="Confirm the incident type, incident date, and applicable collision coverage.")

        issue_codes = intake["consistency"]["issues"]
        issue_facts = []
        for code in issue_codes:
            if code.startswith("estimate_"):
                item = _derived(claim_id, "intake_issue", f"intake-{code}", f"Intake reported {code}.", {"value": code},
                                source="form", ref=f"intake#{code}")
                source.append(item)
                issue_facts.append(item)
        estimate_facts = [estimate_date, estimate_amount, currency]
        complete = all(estimate_facts) and not issue_facts
        confirmation = one("estimate_confirmation")
        repair_disputed = any(fact in disputed for fact in [*estimate_facts, confirmation] if fact)
        estimate_request = (
            "Confirm or correct the proposed estimate fields against the archived scan."
            if "estimate_ocr_unconfirmed" in issue_codes else
            "Provide a readable repair estimate with selectable text; the supplied PDF contains an image-only page."
            if "estimate_scan_only" in issue_codes else
            "Provide a readable repair estimate for the declared accident."
        )
        if earlier:
            check("repair_evidence", "C-03", "missing", "The supplied estimate is for an earlier incident.",
                  [description, incident_date, estimate_date, earlier],
                  request="Provide a repair estimate for the current accident.")
        elif repair_disputed:
            check("repair_evidence", "C-03", "conflicting", "The repair estimate facts are disputed.",
                  [description, *estimate_facts, confirmation, dispute],
                  request="Verify the disputed repair estimate fields against the source document.")
        elif not complete or not description:
            request = (estimate_request
                       if not complete else "Provide a description of the declared accident.")
            check("repair_evidence", "C-03", "missing", "The claim lacks complete repair evidence or an incident description.",
                  [description, *estimate_facts, *issue_facts, *by_kind.get("estimate_document_status", []),
                   *by_kind.get("attachment_ref", [])], request=request)
        else:
            message = ("The reviewer confirmed the estimate fields against the archived scan." if confirmation else
                       "An incident description and a readable estimate are available.")
            check("repair_evidence", "C-03", "met", message, [description, *estimate_facts, confirmation])

        declared_area = one("incident_impact_location") or description
        repair_areas = by_kind.get("estimate_damage_area", []) if complete and not earlier and not repair_disputed else []
        damage_status = _damage_status(value(declared_area), "; ".join(value(area) for area in repair_areas))
        if any(fact in disputed for fact in [declared_area, *repair_areas] if fact):
            check("damage_location", "C-01", "conflicting", "The declared impact or documented repair area is disputed.",
                  [declared_area, *repair_areas, dispute],
                  request="Verify the disputed impact or repair area against the source.")
        elif damage_status == "conflicting":
            check("damage_location", "C-01", "conflicting", "The declared impact and documented repair areas conflict.",
                  [declared_area, *repair_areas], request="Reconcile the declared impact location with the repair area on the estimate.")
        elif damage_status == "met":
            check("damage_location", "C-01", "met", "The declared impact and documented repair areas are consistent.",
                  [declared_area, *repair_areas])
        else:
            check("damage_location", "C-01", "missing", "Comparable impact and repair areas are unavailable.",
                  [declared_area, *repair_areas])

        if complete and not earlier and not repair_disputed:
            document = estimate_date["attributes"]
            group = document.get("document_version") or document["document_sha256"]
            date_disputed = incident_date is not None and incident_date in disputed
            date_conflict = bool(incident_date and not date_disputed and value(estimate_date) < value(incident_date))
            identity_unresolved = date_conflict or date_disputed or incident_date is None
            link_request = "Verify whether this estimate belongs to the declared accident."
            date_request = (link_request if date_conflict else "Verify the disputed accident date." if date_disputed
                            else "Provide the declared accident date." if incident_date is None else None)
            check("estimate_date_alignment", "C-04",
                  "conflicting" if date_conflict else "unmet" if date_disputed else "met" if incident_date else "missing",
                  (f'The estimate date {value(estimate_date)} precedes the declared accident date {value(incident_date)}.'
                   if date_conflict else "The declared accident date is disputed." if date_disputed else
                   "The estimate date was checked against the declared accident date." if incident_date else
                   "The accident date is unavailable for comparison."),
                  [estimate_date, incident_date, dispute if date_disputed else None], group=group,
                  classification="unresolved_document_identity" if identity_unresolved else None,
                  request=date_request)
            if form_amount and form_amount in disputed:
                check("estimate_amount_alignment", "C-04", "unmet", "The declared amount is disputed.",
                      [form_amount, dispute], group=group, request="Verify the disputed declared amount.")
            elif form_amount and value(currency) == "EUR":
                total = Decimal(str(value(form_amount)))
                delta = abs(total - Decimal(str(value(estimate_amount))))
                material = delta >= max(Decimal("50"), total * Decimal("0.05"))
                rounding = Decimal("0") < delta <= ROUNDING_TOLERANCE
                status = "conflicting" if material else "unmet" if delta and not rounding else "met"
                classification = ("material_amount_difference" if material else "nonmaterial_amount_difference"
                                  if status == "unmet" else "rounding" if rounding else "equal")
                message = (f'The form reports EUR {value(form_amount)} and the estimate reports EUR {value(estimate_amount)}.'
                           if delta else "The form and estimate report the same EUR amount.")
                if rounding:
                    message += " The difference is within the one-cent rounding tolerance."
                check("estimate_amount_alignment", "C-04", status, message,
                      [form_amount, estimate_amount, currency], group=group,
                      classification=classification, provisional=status != "met" and identity_unresolved,
                      request=date_request if status != "met" and identity_unresolved else
                      "Reconcile the declared amount with the repair estimate." if status != "met" else None)
            else:
                check("estimate_amount_alignment", "C-04", "missing", "Comparable EUR amounts are unavailable.",
                      [form_amount, estimate_amount, currency], group=group,
                      request="Provide comparable declared and estimated amounts in EUR.")

        deductible_disputed = deductible is not None and deductible in disputed
        payable_inputs = complete and not earlier and not repair_disputed and value(currency) == "EUR" and deductible is not None and not deductible_disputed
        check("deductible_inputs", "C-05", "met" if payable_inputs else "conflicting" if deductible_disputed else "missing",
              "The estimate and policy deductible are available in EUR." if payable_inputs else
              "The policy deductible is disputed." if deductible_disputed else
              "A current EUR estimate and policy deductible are required to calculate payment.",
              [deductible, earlier] if earlier else [estimate_amount, currency, deductible, dispute if deductible_disputed else None],
              request=("Confirm the deductible under the policy." if deductible is None or deductible_disputed else
                       "Provide a repair estimate for the current accident." if earlier else
                       "Verify the disputed repair estimate fields against the source document." if repair_disputed else
                       estimate_request if not complete else
                       "Provide comparable declared and estimated amounts in EUR.") if not payable_inputs else None)

    conflicts = [item for item in checks if item["attributes"]["status"] == "conflicting"]
    signals = [item for item in conflicts if item["attributes"]["clause_id"] == "C-04"]
    groups = {}
    for signal in signals:
        attrs = signal["attributes"]
        group = groups.setdefault(attrs["related_group"], {"source": attrs["related_group"], "signals": [], "scored_signals": []})
        group["signals"].append(attrs["code"])
        if not attrs["provisional"]:
            group["scored_signals"].append(attrs["code"])
    scored = any(group["scored_signals"] for group in groups.values())
    store["fraud"] = {
        "score": 0.8 if scored else 0,
        "signals": [item["attributes"]["code"] for item in signals],
        "groups": list(groups.values()),
        "rationale": ("Document identity is unresolved or a material amount difference is confirmed for review. "
                      "Related signals count once, and provisional amounts add no weight."
                      if scored else
                      "Provisional amount signals add no weight while the accident date is unresolved." if groups else
                      "No unresolved document identity or material amount contradiction contributes to the score."),
    }
    issues = list(store["consistency"]["issues"])
    issues.extend(item["attributes"]["code"] for item in checks
                  if item["attributes"]["status"] != "met" and item["attributes"]["request"])
    store["consistency"] = {
        "status": "inconsistent" if conflicts else "ambiguous" if issues else "consistent",
        "issues": issues,
    }
    validate_evidence_store(store)
    return store

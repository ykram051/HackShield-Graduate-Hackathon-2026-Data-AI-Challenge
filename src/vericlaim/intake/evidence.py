import json
import math
import re
from collections.abc import Mapping, Sequence
from copy import deepcopy
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from vericlaim.evidence_store import IntakeValidationError, validate_evidence_store

from .archive import DocumentArchive
from .pdf import PDF_ERRORS, extract_pdf_lines


_ESTIMATE_ISSUES = {
    "estimate_missing",
    "estimate_unreadable",
    "estimate_malformed",
    "estimate_multiple",
    "estimate_scan_only",
    "estimate_ocr_unconfirmed",
}
_ESTIMATE_KINDS = {"estimate_amount", "estimate_currency", "estimate_date", "estimate_document_status",
                   "estimate_damage_area", "estimate_confirmation"}
_ESTIMATE_SUFFIXES = {".txt", ".pdf"}
_TOTAL = re.compile(r"\s*Montant total TTC\s*:(.*)", re.IGNORECASE)
_ESTIMATE_DATE = re.compile(r"\s*Date du devis\s*:(.*)", re.IGNORECASE)
_AREA = re.compile(r"\s*(?:Zone|Damage area)\s*:(.*)", re.IGNORECASE)
_REPAIR_LINE = re.compile(
    r"(?=.*\b(?:front|rear|left|right|avant|arri[eè]re|gauche|droit[e]?)\b)"
    r"(?=.*\b(?:repair[s]?|replace(?:ment)?|bumper|réparation|reparation|pare-chocs)\b).+", re.IGNORECASE,
)
_PRICE = re.compile(r"([0-9]+(?:[.,][0-9]{1,2})?)\s+([A-Za-z]{3})")


def _object(value, field):
    if not isinstance(value, Mapping):
        raise IntakeValidationError("invalid_input", f"{field} must be an object")
    return value


def _string(value, field):
    if not isinstance(value, str) or not value.strip():
        raise IntakeValidationError("invalid_input", f"{field} must be a nonempty string")
    return value


def _date(value, field):
    value = _string(value, field)
    try:
        if date.fromisoformat(value).isoformat() == value:
            return value
    except ValueError:
        pass
    raise IntakeValidationError("invalid_input", f"{field} must be a valid YYYY-MM-DD date")


def _amount(value, field):
    if type(value) not in (int, float) or value < 0 or (
        isinstance(value, float) and not math.isfinite(value)
    ):
        raise IntakeValidationError("invalid_input", f"{field} must be a finite nonnegative number")
    return value


def _sequence(value, field):
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        raise IntakeValidationError("invalid_input", f"{field} must be an array")
    return value


def _fact(claim_id, source_type, source_ref, kind, value, *, document_sha256=None, document_version=None, **location):
    attributes = {"kind": kind, "value": value, **location}
    if document_sha256 is not None:
        attributes["document_sha256"] = document_sha256
    if document_version is not None:
        attributes["document_version"] = document_version
    identity = json.dumps([claim_id, source_type, source_ref, attributes], sort_keys=True)
    return {
        "evidence_id": f"ev-{kind.replace('_', '-')}-{sha256(identity.encode()).hexdigest()}",
        "source_type": source_type,
        "source_ref": source_ref,
        "claim": f"{kind.replace('_', ' ')}: {value}",
        "confidence": 1,
        "attributes": attributes,
    }


def extract_estimate_fields(lines, reference):
    """Parse unique labelled passages from page/line/text triples."""
    extracted = []
    for pattern, field in ((_TOTAL, "estimate_amount"), (_ESTIMATE_DATE, "estimate_date")):
        matches = [
            (page, number, line, match.group(1).strip())
            for page, number, line in lines
            if (match := pattern.fullmatch(line))
        ]
        if len(matches) != 1:
            continue
        page, number, passage, value = matches[0]
        locator = f"page={page}&line={number}" if page else f"L{number}"
        location = {"page": page, "passage": passage} if page else {}
        source = f"{Path(reference).as_posix()}#{locator}"
        if field == "estimate_amount":
            price = _PRICE.fullmatch(value)
            if price is None:
                continue
            amount = Decimal(price[1].replace(",", "."))
            try:
                numeric = _amount(float(amount), field)
                if amount == amount.to_integral_value():
                    numeric = int(amount)
                elif Decimal(str(numeric)) != amount:
                    continue
            except (ValueError, OverflowError):
                continue
            values = {"estimate_amount": numeric, "estimate_currency": price[2].upper()}
        else:
            try:
                values = {"estimate_date": _date(value, field)}
            except IntakeValidationError:
                continue
        extracted.extend((source, kind, fact_value, location) for kind, fact_value in values.items())
    for page, number, passage in lines:
        label = _AREA.fullmatch(passage)
        value = label[1].strip() if label else passage.strip() if _REPAIR_LINE.fullmatch(passage) else ""
        if not value:
            continue
        locator = f"page={page}&line={number}" if page else f"L{number}"
        extracted.append((
            f"{Path(reference).as_posix()}#{locator}", "estimate_damage_area", value,
            {"page": page, "passage": passage} if page else {},
        ))
    return extracted


def _read_estimate(claim_id, fixture_dir, reference, archive, *, require_complete=False):
    if reference is None:
        return [], "estimate_missing"
    path = fixture_dir / reference
    try:
        raw = path.read_bytes()
        pdf = path.suffix.lower() == ".pdf"
        if pdf:
            lines, scans, page_count = extract_pdf_lines(raw)
        else:
            lines = [(None, i, line) for i, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1)]
            scans = []
    except FileNotFoundError:
        return [], "estimate_missing"
    except PDF_ERRORS:
        return [], "estimate_unreadable"

    # Git can change line endings when checking out the same estimate on Windows.
    digest = sha256(raw if pdf else raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")).hexdigest()
    extracted = extract_estimate_fields(lines, reference)
    core = {"estimate_amount", "estimate_currency", "estimate_date"}
    issue = "estimate_scan_only" if scans else None if core <= {item[1] for item in extracted} else "estimate_malformed"
    if issue and require_complete:
        return [], issue
    if scans:
        extracted.extend(
            (f"{Path(reference).as_posix()}#page={page}", "estimate_document_status", "image_only",
             {"page": page, "page_count": page_count})
            for page in scans
        )
    version = archive.save(raw) if archive is not None and (pdf or extracted) else None
    facts = [
        _fact(claim_id, "pdf", source, kind, value, document_sha256=digest, document_version=version, **location)
        for source, kind, value, location in extracted
    ]
    return facts, issue


def build_evidence_store(
    claim: Mapping,
    policy: Mapping,
    attachment_refs: Sequence[str],
    *,
    fixture_dir: str | Path,
    claim_ref: str = "claim.json#",
    policy_ref: str = "policy.json#",
    archive: DocumentArchive | None = None,
    claim_version: str | None = None,
    policy_version: str | None = None,
) -> dict:
    """Build the Agent 1 handoff from synthetic claim and policy records."""
    claim = _object(claim, "claim")
    policy = _object(policy, "policy")
    claim_id = _string(claim.get("claim_id"), "claim_id")
    policy_id = _string(claim.get("policy_id"), "policy_id")
    if policy.get("policy_id") != policy_id:
        raise IntakeValidationError("invalid_input", "claim and policy IDs do not match")
    domain = claim.get("domain", "auto")
    if domain != "auto":
        raise IntakeValidationError("invalid_input", "domain must be auto")
    incident = _object(claim.get("incident"), "incident")
    attachments = [
        _string(reference, f"attachments/{index}")
        for index, reference in enumerate(_sequence(attachment_refs, "attachments"))
    ]
    coverage = _sequence(policy.get("coverage"), "coverage")
    effective_from = _date(policy.get("effective_from"), "effective_from")
    effective_to = _date(policy.get("effective_to"), "effective_to")
    if effective_from > effective_to:
        raise IntakeValidationError("invalid_input", "policy effective dates are reversed")

    form_fields = [
        ("claim_id", "/claim_id", claim_id),
        ("claim_policy_id", "/policy_id", policy_id),
        ("incident_date", "/incident/date", _date(incident.get("date"), "incident/date")),
        ("incident_type", "/incident/type", _string(incident.get("type"), "incident/type")),
        ("incident_description", "/incident/description", _string(incident.get("description"), "incident/description")),
        ("form_amount_eur", "/estimated_amount_eur", _amount(claim.get("estimated_amount_eur"), "estimated_amount_eur")),
    ]
    for field in ("domain", "reported_by"):
        if field in claim:
            form_fields.append((field, f"/{field}", _string(claim[field], field)))
    if "impact_location" in incident:
        form_fields.append(("incident_impact_location", "/incident/impact_location",
                            _string(incident["impact_location"], "incident/impact_location")))
    form_fields.extend(("attachment_ref", f"/attachments/{index}", ref) for index, ref in enumerate(attachments))
    policy_fields = [
        ("policy_id", "/policy_id", policy_id),
        ("policy_product", "/product", _string(policy.get("product"), "product")),
        ("policy_effective_from", "/effective_from", effective_from),
        ("policy_effective_to", "/effective_to", effective_to),
        ("policy_deductible_eur", "/deductible_eur", _amount(policy.get("deductible_eur"), "deductible_eur")),
    ]
    policy_fields.extend(
        ("policy_coverage", f"/coverage/{index}", _string(item, f"coverage/{index}"))
        for index, item in enumerate(coverage)
    )
    if not coverage:
        policy_fields.append(("policy_coverage", "/coverage", []))
    facts = [
        _fact(claim_id, "form", claim_ref + pointer, kind, value, document_version=claim_version)
        for kind, pointer, value in form_fields
    ]
    facts.extend(
        _fact(claim_id, "contract", policy_ref + pointer, kind, value, document_version=policy_version)
        for kind, pointer, value in policy_fields
    )

    estimates = [ref for ref in attachments if Path(ref).suffix.lower() in _ESTIMATE_SUFFIXES]
    if len(estimates) > 1:
        document_facts, issue = [], "estimate_multiple"
    else:
        document_facts, issue = _read_estimate(
            claim_id, Path(fixture_dir), next(iter(estimates), None), archive
        )
    store = {
        "claim_id": claim_id,
        "domain": domain,
        "evidences": facts + document_facts,
        "fraud": {"score": 0, "signals": []},
        "consistency": {"status": "ambiguous" if issue else "consistent", "issues": [issue] if issue else []},
    }
    validate_evidence_store(store)
    return store


def replace_estimate(
    claim: Mapping,
    new_estimate: str | Path,
    previous: dict,
    *,
    fixture_dir: str | Path,
    archive: DocumentArchive | None = None,
    allow_scan: bool = False,
) -> dict:
    """Return a new Agent 1 snapshot for the same claim with a valid uploaded estimate."""
    claim_id = _string(_object(claim, "claim").get("claim_id"), "claim_id")
    validate_evidence_store(previous)
    if claim_id != previous["claim_id"]:
        raise IntakeValidationError("invalid_input", "previous snapshot belongs to a different claim")
    if not isinstance(new_estimate, (str, Path)) or Path(new_estimate).suffix.lower() not in _ESTIMATE_SUFFIXES:
        raise IntakeValidationError("invalid_input", "replacement must be a .txt or .pdf file")
    if allow_scan and archive is None:
        raise IntakeValidationError("invalid_input", "scan review requires a document archive")
    facts, issue = _read_estimate(claim_id, Path(fixture_dir), str(new_estimate), archive,
                                  require_complete=not allow_scan)
    if issue and (issue != "estimate_scan_only" or not allow_scan):
        raise IntakeValidationError(issue, str(new_estimate))
    if issue:
        facts = [fact for fact in facts if fact["attributes"]["kind"] == "estimate_document_status"]
        issue = "estimate_ocr_unconfirmed"
    return _replace_estimate_facts(previous, facts, issue)


def _replace_estimate_facts(previous, facts, issue=None):
    store = deepcopy(previous)
    store["evidences"] = [
        fact
        for fact in store["evidences"]
        if fact.get("attributes", {}).get("kind") not in _ESTIMATE_KINDS
    ] + facts
    consistency = store["consistency"]
    had_estimate_issue = any(issue in _ESTIMATE_ISSUES for issue in consistency["issues"])
    consistency["issues"] = [issue for issue in consistency["issues"] if issue not in _ESTIMATE_ISSUES]
    if issue:
        consistency["issues"].append(issue)
        consistency["status"] = "ambiguous"
    elif had_estimate_issue and consistency["status"] == "ambiguous" and not consistency["issues"]:
        consistency["status"] = "consistent"
    validate_evidence_store(store)
    return store


def confirm_scan(previous, submitted, pages, proposals):
    """Create authoritative facts from explicit reviewer entries for an archived scan."""
    validate_evidence_store(previous)
    if "estimate_ocr_unconfirmed" not in previous["consistency"]["issues"]:
        raise ValueError("there is no pending scan to confirm")
    required = {"estimate_amount", "estimate_currency", "estimate_date"}
    if not required <= submitted.keys() or any(not str(submitted[key]).strip() for key in required):
        raise ValueError("confirm or correct the date, amount and currency")
    lines = [(1, 1, f'Montant total TTC: {submitted["estimate_amount"]} {submitted["estimate_currency"]}'),
             (1, 2, f'Date du devis: {submitted["estimate_date"]}')]
    if submitted.get("estimate_damage_area"):
        lines.append((1, 3, f'Zone: {submitted["estimate_damage_area"]}'))
    values = {kind: value for _, kind, value, _ in extract_estimate_fields(lines, "confirmation")}
    if not required <= values.keys():
        raise ValueError("enter a valid ISO date, unsigned amount and three-letter currency")
    scan = next(fact for fact in previous["evidences"] if fact["attributes"]["kind"] == "estimate_document_status")
    attrs = scan["attributes"]
    facts = []
    for kind, value in values.items():
        supplied_page = str(pages.get(kind, ""))
        if re.fullmatch(r"[0-9]+", supplied_page) is None:
            raise ValueError("select a whole supporting page number for every confirmed field")
        page = int(supplied_page)
        if not 1 <= page <= attrs["page_count"]:
            raise ValueError("confirmation page is outside the archived scan")
        proposed = proposals.get(kind)
        facts.append(_fact(previous["claim_id"], "pdf", scan["source_ref"].rsplit("#", 1)[0] + f"#page={page}",
                           kind, value, document_sha256=attrs["document_sha256"],
                           document_version=attrs["document_version"], page=page, review_confirmed=True,
                           proposed=proposed))
    confirmation = _fact(previous["claim_id"], "form", "review#scan-confirmation", "estimate_confirmation",
                         {fact["attributes"]["kind"]: {"value": fact["attributes"]["value"],
                           "page": fact["attributes"]["page"]} for fact in facts},
                         confirmed_document_version=attrs["document_version"])
    return _replace_estimate_facts(previous, [*facts, confirmation])

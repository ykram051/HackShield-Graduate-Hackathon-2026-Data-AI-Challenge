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
}
_ESTIMATE_KINDS = {"estimate_amount", "estimate_currency", "estimate_date", "estimate_document_status"}
_ESTIMATE_SUFFIXES = {".txt", ".pdf"}
_TOTAL = re.compile(r"\s*Montant total TTC\s*:(.*)", re.IGNORECASE)
_ESTIMATE_DATE = re.compile(r"\s*Date du devis\s*:(.*)", re.IGNORECASE)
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
            except (ValueError, OverflowError):
                continue
            values = {"estimate_amount": numeric, "estimate_currency": price[2].upper()}
        else:
            try:
                values = {"estimate_date": _date(value, field)}
            except IntakeValidationError:
                continue
        extracted.extend((source, kind, fact_value, location) for kind, fact_value in values.items())
    return extracted


def _read_estimate(claim_id, fixture_dir, reference, archive, *, require_complete=False):
    if reference is None:
        return [], "estimate_missing"
    path = fixture_dir / reference
    try:
        raw = path.read_bytes()
        pdf = path.suffix.lower() == ".pdf"
        if pdf:
            lines, scans = extract_pdf_lines(raw)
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
    issue = "estimate_scan_only" if scans else None if len(extracted) == 3 else "estimate_malformed"
    if issue and require_complete:
        return [], issue
    if scans:
        extracted.extend(
            (f"{Path(reference).as_posix()}#page={page}", "estimate_document_status", "image_only", {"page": page})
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
) -> dict:
    """Return a new Agent 1 snapshot for the same claim with a valid uploaded estimate."""
    claim_id = _string(_object(claim, "claim").get("claim_id"), "claim_id")
    validate_evidence_store(previous)
    if claim_id != previous["claim_id"]:
        raise IntakeValidationError("invalid_input", "previous snapshot belongs to a different claim")
    if not isinstance(new_estimate, (str, Path)) or Path(new_estimate).suffix.lower() not in _ESTIMATE_SUFFIXES:
        raise IntakeValidationError("invalid_input", "replacement must be a .txt or .pdf file")
    facts, issue = _read_estimate(claim_id, Path(fixture_dir), str(new_estimate), archive, require_complete=True)
    if issue:
        raise IntakeValidationError(issue, str(new_estimate))

    store = deepcopy(previous)
    store["evidences"] = [
        fact
        for fact in store["evidences"]
        if not (
            fact["source_type"] == "pdf"
            and fact.get("attributes", {}).get("kind") in _ESTIMATE_KINDS
        )
    ] + facts
    consistency = store["consistency"]
    had_estimate_issue = any(issue in _ESTIMATE_ISSUES for issue in consistency["issues"])
    consistency["issues"] = [issue for issue in consistency["issues"] if issue not in _ESTIMATE_ISSUES]
    if had_estimate_issue and consistency["status"] == "ambiguous" and not consistency["issues"]:
        consistency["status"] = "consistent"
    validate_evidence_store(store)
    return store

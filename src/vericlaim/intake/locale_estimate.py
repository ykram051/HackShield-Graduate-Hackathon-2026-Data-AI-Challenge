"""Recover narrowly supported locale formats from the original archived estimate."""

import re
from datetime import date

from .evidence import _ESTIMATE_KINDS, _fact, _replace_estimate_facts, extract_estimate_fields
from .pdf import extract_pdf_lines


_CORE = {"estimate_amount", "estimate_currency", "estimate_date"}
_TOTAL = re.compile(
    r"(\s*Montant total TTC\s*:\s*)"
    r"([0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+|[0-9]+)([.,][0-9]{1,2})?"
    r"\s*([A-Za-z]{3}|€)\s*",
    re.IGNORECASE,
)
_DATE = re.compile(r"(\s*Date du devis\s*:\s*)([0-9]{2})/([0-9]{2})/([0-9]{4})\s*", re.IGNORECASE)


def _normalize(passage):
    total = _TOTAL.fullmatch(passage)
    if total:
        label, whole, fraction, currency = total.groups()
        digits = re.sub(r"[ \u00a0\u202f]", "", whole)
        return f"{label}{digits}{fraction or ''} {'EUR' if currency == '€' else currency}"
    match = _DATE.fullmatch(passage)
    if match:
        label, day, month, year = match.groups()
        # Dates like 06/07/2027 need confirmation without a documented locale.
        if int(day) > 12:
            try:
                return label + date(int(year), int(month), int(day)).isoformat()
            except ValueError:
                pass
    return passage


def recover_locale_fields(store, archive):
    """Complete a partial estimate using only its archived bytes and unambiguous fields."""
    if "estimate_malformed" not in store["consistency"]["issues"]:
        return store
    current = [fact for fact in store["evidences"] if fact["attributes"]["kind"] in _ESTIMATE_KINDS]
    if not current:
        return store
    document = current[0]
    attrs = document["attributes"]
    if not attrs.get("document_version"):
        return store
    raw, _ = archive.reopen(document)
    filename = document["source_ref"].rsplit("#", 1)[0]
    if filename.lower().endswith(".pdf"):
        lines, scans, _ = extract_pdf_lines(raw)
        if scans:
            return store
    else:
        lines = [(None, index, line) for index, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1)]
    normalized = [(page, number, _normalize(line)) for page, number, line in lines]
    if normalized == lines:
        return store
    parsed = extract_estimate_fields(normalized, filename)
    if not _CORE <= {kind for _, kind, _, _ in parsed}:
        return store
    passages = {
        f"{filename}#page={page}&line={number}" if page else f"{filename}#L{number}": passage
        for page, number, passage in lines
    }
    present = {fact["attributes"]["kind"] for fact in current}
    recovered = [
        _fact(store["claim_id"], "pdf", source, kind, value,
              document_sha256=attrs["document_sha256"], document_version=attrs["document_version"],
              **{**location, "passage": passages[source]})
        for source, kind, value, location in parsed if kind in _CORE - present
    ]
    return _replace_estimate_facts(store, [*current, *recovered]) if recovered else store

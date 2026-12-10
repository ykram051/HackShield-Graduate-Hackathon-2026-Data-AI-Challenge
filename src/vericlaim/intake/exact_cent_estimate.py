"""Recover estimates with zero-only precision beyond the second decimal place."""

import re

from .evidence import _ESTIMATE_KINDS, _fact, _replace_estimate_facts, extract_estimate_fields
from .locale_estimate import _normalize, recover_locale_fields
from .pdf import extract_pdf_lines


_ZERO_TAIL = re.compile(
    r"(\s*Montant total TTC\s*:\s*"
    r"(?:[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+|[0-9]+)[.,][0-9]{2})"
    r"0+(\s*(?:[A-Za-z]{3}|€)\s*)",
    re.IGNORECASE,
)
_ESTIMATE_FIELDS = {"estimate_amount", "estimate_currency", "estimate_date"}


def recover_exact_cent_fields(store, archive):
    """Try locale-v2 first, then allow only value-preserving removal of trailing zeros."""
    prior = recover_locale_fields(store, archive)
    if "estimate_malformed" not in prior["consistency"]["issues"]:
        return prior
    current = [fact for fact in prior["evidences"] if fact["attributes"]["kind"] in _ESTIMATE_KINDS]
    if not current or not current[0]["attributes"].get("document_version"):
        return prior
    document = current[0]
    attrs = document["attributes"]
    raw, _ = archive.reopen(document)
    filename = document["source_ref"].rsplit("#", 1)[0]
    if filename.lower().endswith(".pdf"):
        lines, scans, _ = extract_pdf_lines(raw)
        if scans:
            return prior
    else:
        lines = [(None, index, line) for index, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1)]
    if not any(_ZERO_TAIL.fullmatch(line) for _, _, line in lines):
        return prior
    normalized = []
    for page, number, line in lines:
        tail = _ZERO_TAIL.fullmatch(line)
        normalized.append((page, number, _normalize(tail[1] + tail[2] if tail else line)))
    parsed = extract_estimate_fields(normalized, filename)
    if not _ESTIMATE_FIELDS <= {kind for _, kind, _, _ in parsed}:
        return prior

    passages = {f"{filename}#page={page}&line={number}" if page else f"{filename}#L{number}": line
                for page, number, line in lines}
    missing = _ESTIMATE_FIELDS - {item["attributes"]["kind"] for item in current}
    recovered = [
        _fact(prior["claim_id"], "pdf", source, kind, value,
              document_sha256=attrs["document_sha256"], document_version=attrs["document_version"],
              **{**location, "passage": passages[source]})
        for source, kind, value, location in parsed if kind in missing
    ]
    return _replace_estimate_facts(prior, [*current, *recovered]) if recovered else prior

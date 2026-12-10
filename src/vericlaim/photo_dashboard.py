"""Read-only comparison and source drill-down for the photo retest."""

import json
from pathlib import PurePosixPath
from urllib.parse import urlencode

from vericlaim.evaluation_dashboard import _STYLE, _table, _text, _value
from vericlaim.image_retest import BASELINE, CANDIDATE, DEFAULT_OUTPUT
from vericlaim.intake.archive import DocumentArchive


def _reports(root):
    document = json.loads((root / "photo-retest.json").read_bytes())
    return tuple(document["engines"][engine] for engine in (BASELINE, CANDIDATE))


def _source_url(engine, case, fact):
    return _text("/evaluation/photo-source?" + urlencode({
        "engine": engine, "case": case, "id": fact["evidence_id"],
    }))


def _facts(row):
    return row["evidence_store"]["evidences"]


def reopen_photo_source(engine, case_id, evidence_id, root=DEFAULT_OUTPUT):
    if engine not in (BASELINE, CANDIDATE):
        raise ValueError("unknown photo engine")
    run = _reports(root)[engine == CANDIDATE]
    case = next(row for row in run["rows"] if row["id"] == case_id)
    fact = next(fact for fact in _facts(case) if fact["evidence_id"] == evidence_id)
    raw, _ = DocumentArchive(root / engine / "documents").reopen(fact)
    suffix = PurePosixPath(fact["source_ref"].rsplit("#", 1)[0]).suffix.lower()
    mime = "text/plain; charset=utf-8"
    if fact["attributes"]["kind"] == "image_file":
        mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
                ".webp": "image/webp", ".svg": "image/svg+xml"}.get(suffix, "application/octet-stream")
    return raw, mime


def _outcome(values):
    payout = f' · €{values["payout"]:,.2f}' if values["payout"] is not None else ""
    return f'{_value(values["decision"])} · {_value(values["route"])}{payout}'


def _detail(engine, row, by_case):
    decision = row["decision_record"]
    facts = {fact["evidence_id"]: fact for fact in _facts(row)}
    case = row["id"]
    requests = "".join(f'<li>{_text(request["message"])}</li>' for request in decision["review_requests"])
    reasons = "".join(f'<li>{_text(reason["message"])}</li>' for reason in decision["reasons"])
    citations = dict.fromkeys([*decision["citations"], *(ref for request in decision["review_requests"]
                                                       for ref in request["citations"])])
    links = []
    photo_links = []

    def add_photo(item, owner):
        url = _source_url(engine, owner, item)
        caption = f'{owner} · {item["source_ref"]}'
        photo_links.append(f'<figure><a href="{url}"><img src="{url}" alt="{_text(caption)}"></a>'
                           f'<figcaption>{_text(caption)}</figcaption></figure>')

    for ref in citations:
        fact = facts[ref]
        if fact["attributes"].get("document_version"):
            links.append(f'<li><a href="{_source_url(engine, case, fact)}">{_text(fact["claim"])}</a></li>')
    for fact in facts.values():
        attrs = fact["attributes"]
        if attrs["kind"] == "image_file":
            add_photo(fact, case)
        elif attrs["kind"] == "image_prior_use" and attrs["value"]["match"] == "crop_aligned":
            value = attrs["value"]
            prior = value["claim_id"].removeprefix("IMG-")
            for previous in _facts(by_case[prior]):
                if previous["attributes"]["kind"] == "image_file" and previous["source_ref"] == value["photo"]:
                    current_distance = value["distance"] / 1000
                    links.append(f'<li>Centered-crop match to {_text(prior)} · aligned distance {current_distance:.3f}</li>')
                    add_photo(previous, prior)
    return (f'<article><h3>{engine}</h3><p>{_outcome(row["observed"])}</p>'
            f'<p>Review score {decision["fraud_score"]:.2f}</p><ul>{reasons}{requests}</ul>'
            f'<details open><summary>Evidence links</summary><ul>{"".join(links)}</ul></details>'
            f'<div class="photo-pair">{"".join(photo_links)}</div></article>')


def render_photo_retest(css, *, show="changed", case_id=None, root=DEFAULT_OUTPUT):
    filters = {"changed": "Changed cases", "regressions": "Regressions", "all": "All cases"}
    if show not in filters:
        raise ValueError("unknown photo comparison filter")
    header = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<title>Photo retest</title><style>{css}{_STYLE}'
        '.photo-pair{display:flex;flex-wrap:wrap}.photo-pair figure{width:min(180px,100%);margin:8px}'
        '.photo-pair img{width:100%;height:auto}</style><main class="dashboard">'
        '<header><h1>Photo retest</h1><nav><a href="/evaluation">Evaluation</a></nav></header>'
    )
    try:
        old, new = _reports(root)
    except (OSError, ValueError, KeyError):
        return header + '<p>Generate both photo runs with <code>python -m vericlaim.image_retest</code>.</p></main></html>'
    before, after = ({row["id"]: row for row in run["rows"]} for run in (old, new))
    if before.keys() != after.keys() or any(before[key]["expected"] != after[key]["expected"] for key in before):
        raise ValueError("photo retest reports do not contain the same cases and labels")
    regressions = {key for key in before if before[key]["match"] and not after[key]["match"]}
    improvements = {key for key in before if not before[key]["match"] and after[key]["match"]}
    nav = []
    for key, label in filters.items():
        count = f" ({len(regressions)})" if key == "regressions" else ""
        nav.append(f'<a href="/evaluation?comparison=photos&amp;show={key}">{label}{count}</a>')
    rows = []
    for key, old_row in before.items():
        new_row = after[key]
        changed = old_row["observed"] != new_row["observed"]
        if show == "regressions" and key not in regressions or show == "changed" and not changed:
            continue
        href = _text("/evaluation?" + urlencode({"comparison": "photos", "show": show, "case": key}) + "#case")
        status = "Regression" if key in regressions else "Corrected" if key in improvements else "Changed" if changed else "Unchanged"
        rows.append(f'<tr><th scope="row"><a href="{href}">{_text(key)}</a></th>'
                    f'<td>{_outcome(new_row["expected"])}</td><td>{_outcome(old_row["observed"])}</td>'
                    f'<td>{_outcome(new_row["observed"])}</td><td>{status}</td></tr>')
    detail = ""
    if case_id:
        if case_id not in before:
            raise ValueError("unknown photo case")
        detail = (f'<section id="case"><h2>{_text(case_id)}</h2><div class="columns">'
                  + _detail(BASELINE, before[case_id], before) + _detail(CANDIDATE, after[case_id], after)
                  + '</div></section>')
    summary_rows = []
    for label, key in (("Outcome agreement", "outcome_matches"), ("Missed reviews", "missed_reviews"),
                       ("Unnecessary escalations", "unnecessary_escalations"), ("Unresolved citations", "unresolved_citations")):
        a, b = old["summary"][key], new["summary"][key]
        values = (f"{a}/{len(before)}", f"{b}/{len(after)}") if key == "outcome_matches" else (
            (len(a), len(b)) if isinstance(a, list) else (a, b))
        summary_rows.append(f'<tr><th scope="row">{label}</th><td>{values[0]}</td><td>{values[1]}</td></tr>')
    return (
        header + '<section><h2>Same locked 24 cases</h2><p>Retest after reviewing F09 and F10.</p>'
        + f'<p><strong>{len(improvements)} improvements · {len(regressions)} regressions</strong></p>'
        + _table(("Measure", "Frozen v8", "Candidate v9"), summary_rows) + '</section>'
        + f'<section><h2>Case outcomes</h2><nav class="filters">{" ".join(nav)}</nav>'
        + (_table(("Case", "Expected", "Frozen v8", "Candidate v9", "Result"), rows)
           if rows else "<p>No cases match this filter.</p>") + '</section>' + detail + '</main></html>'
    )

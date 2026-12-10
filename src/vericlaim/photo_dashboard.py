"""Read-only comparison and source drill-down for the photo retest."""

import json
from pathlib import PurePosixPath
from urllib.parse import urlencode

from vericlaim.evaluation_dashboard import _STYLE, _table, _text, _value
from vericlaim.image_retest import BASELINE, CANDIDATE, DEFAULT_OUTPUT
from vericlaim.intake.archive import DocumentArchive
from vericlaim.photo_holdout import DEFAULT_OUTPUT as FRESH_OUTPUT
from vericlaim.registered_photo_retest import DEFAULT_OUTPUT as REGISTERED_OUTPUT, REGISTERED


PHOTO_COMPARISONS = {"photos": (DEFAULT_OUTPUT, BASELINE, CANDIDATE),
                     "photos-fresh": (FRESH_OUTPUT, BASELINE, CANDIDATE),
                     "photos-registered": (REGISTERED_OUTPUT, CANDIDATE, REGISTERED)}


def _reports(root):
    return json.loads((root / "photo-retest.json").read_bytes())["engines"]


def _source_url(comparison, engine, case, fact):
    return _text("/evaluation/photo-source?" + urlencode({
        "comparison": comparison, "engine": engine, "case": case, "id": fact["evidence_id"],
    }))


def _facts(row):
    return row["evidence_store"]["evidences"]


def reopen_photo_source(engine, case_id, evidence_id, root=DEFAULT_OUTPUT):
    if engine not in (BASELINE, CANDIDATE, REGISTERED):
        raise ValueError("unknown photo engine")
    run = _reports(root)[engine]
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


def _detail(comparison, engine, row, by_case):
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
        url = _source_url(comparison, engine, owner, item)
        caption = f'{owner} · {item["source_ref"]}'
        photo_links.append(f'<figure><a href="{url}"><img src="{url}" alt="{_text(caption)}"></a>'
                           f'<figcaption>{_text(caption)}</figcaption></figure>')

    for ref in citations:
        fact = facts[ref]
        if fact["attributes"].get("document_version"):
            links.append(f'<li><a href="{_source_url(comparison, engine, case, fact)}">{_text(fact["claim"])}</a></li>')
    for fact in facts.values():
        attrs = fact["attributes"]
        if attrs["kind"] == "image_file":
            add_photo(fact, case)
        elif attrs["kind"] == "image_prior_use":
            value = attrs["value"]
            prior = value["claim_id"].removeprefix("IMG-")
            for previous in _facts(by_case[prior]):
                if previous["attributes"]["kind"] == "image_file" and previous["source_ref"] == value["photo"]:
                    if value["match"] == "crop_aligned":
                        current_distance = value["distance"] / 1000
                        links.append(f'<li>Centered-crop match to {_text(prior)} · aligned distance {current_distance:.3f}</li>')
                    elif value["match"] in ("registered_crop", "verified_detail"):
                        method = "Registered crop" if value["match"] == "registered_crop" else "Verified image detail"
                        links.append(f'<li>{method} match to {_text(prior)} · normalized detail distance {value["distance"] / 1000:.3f}</li>')
                    else:
                        match = value["match"].replace("_", " ").capitalize()
                        links.append(f'<li>{_text(match)} match to {_text(prior)}</li>')
                    add_photo(previous, prior)
    return (f'<article><h3>{engine}</h3><p>{_outcome(row["observed"])}</p>'
            f'<p>Review score {decision["fraud_score"]:.2f}</p><ul>{reasons}{requests}</ul>'
            f'<details open><summary>Evidence links</summary><ul>{"".join(links)}</ul></details>'
            f'<div class="photo-pair">{"".join(photo_links)}</div></article>')


def render_photo_retest(css, *, show="changed", case_id=None, root=None, comparison="photos"):
    fresh = comparison == "photos-fresh"
    registered = comparison == "photos-registered"
    default_root, baseline, candidate = PHOTO_COMPARISONS[comparison]
    root = root if root is not None else default_root
    filters = {"changed": "Changed cases", "regressions": "Regressions", "all": "All cases"}
    errors = {"missed-reviews": ("Missed reviews", "missed_reviews"),
              "unnecessary-escalations": ("Unnecessary escalations", "unnecessary_escalations")}
    filters.update({key: label for key, (label, _) in errors.items()})
    if show not in filters:
        raise ValueError("unknown photo comparison filter")
    title = "Photo registration retest" if registered else "Fresh photo holdout" if fresh else "Photo retest"
    before_title = "Frozen v9" if registered else "Frozen v8"
    after_title = "Candidate v10" if registered else "Frozen v9" if fresh else "Candidate v9"
    header = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<title>{title}</title><style>{css}{_STYLE}'
        '.photo-pair{display:flex;flex-wrap:wrap}.photo-pair figure{width:min(180px,100%);margin:8px}'
        '.photo-pair img{width:100%;height:auto}</style><main class="dashboard">'
        f'<header><h1>{title}</h1><nav><a href="/evaluation">Evaluation</a>'
        '<a href="/evaluation?comparison=photos">Photo retest</a>'
        '<a href="/evaluation?comparison=photos-fresh">Fresh photo holdout</a>'
        '<a href="/evaluation?comparison=photos-registered">Photo registration retest</a></nav></header>'
    )
    try:
        report = _reports(root)
        old, new = report[baseline], report[candidate]
    except (OSError, ValueError, KeyError):
        module = "registered_photo_retest" if registered else "photo_holdout" if fresh else "image_retest"
        return header + f'<p>Generate both photo runs with <code>python -m vericlaim.{module}</code>.</p></main></html>'
    before, after = ({row["id"]: row for row in run["rows"]} for run in (old, new))
    if before.keys() != after.keys() or any(before[key]["expected"] != after[key]["expected"] for key in before):
        raise ValueError("photo retest reports do not contain the same cases and labels")
    regressions = {key for key in before if before[key]["match"] and not after[key]["match"]}
    improvements = {key for key in before if not before[key]["match"] and after[key]["match"]}
    nav = []
    for key, label in filters.items():
        count = f" ({len(regressions)})" if key == "regressions" else ""
        if key in errors:
            count = f' ({len(new["summary"][errors[key][1]])})'
        nav.append(f'<a href="/evaluation?comparison={comparison}&amp;show={key}">{label}{count}</a>')
    rows = []
    for key, old_row in before.items():
        new_row = after[key]
        changed = old_row["observed"] != new_row["observed"]
        if show == "regressions" and key not in regressions or show == "changed" and not changed:
            continue
        if show in errors and key not in new["summary"][errors[show][1]]:
            continue
        href = _text("/evaluation?" + urlencode({"comparison": comparison, "show": show, "case": key}) + "#case")
        status = ("Regression" if key in regressions else "Corrected" if key in improvements
                  else "Still disagrees" if not new_row["match"] else "Changed" if changed else "Unchanged")
        rows.append(f'<tr><th scope="row"><a href="{href}">{_text(key)}</a></th>'
                    f'<td>{_outcome(new_row["expected"])}</td><td>{_outcome(old_row["observed"])}</td>'
                    f'<td>{_outcome(new_row["observed"])}</td><td>{status}</td></tr>')
    detail = ""
    if case_id:
        if case_id not in before:
            raise ValueError("unknown photo case")
        rationale = after[case_id].get("reference_rationale")
        explanation = f'<p><strong>Locked reference</strong> · {_text(rationale)}</p>' if rationale else ""
        detail = (f'<section id="case"><h2>{_text(case_id)}</h2>{explanation}<div class="columns">'
                  + _detail(comparison, baseline, before[case_id], before)
                  + _detail(comparison, candidate, after[case_id], after)
                  + '</div></section>')
    summary_rows = []
    for label, key in (("Outcome agreement", "outcome_matches"), ("Missed reviews", "missed_reviews"),
                       ("Unnecessary escalations", "unnecessary_escalations"), ("Unresolved citations", "unresolved_citations")):
        a, b = old["summary"][key], new["summary"][key]
        values = (f"{a}/{len(before)}", f"{b}/{len(after)}") if key == "outcome_matches" else (
            (len(a), len(b)) if isinstance(a, list) else (a, b))
        summary_rows.append(f'<tr><th scope="row">{label}</th><td>{values[0]}</td><td>{values[1]}</td></tr>')
    return (
        header + '<section><h2>24 locked cases</h2>'
        + ('<p>New crops, camera views and controls locked before either engine ran.</p>' if fresh
           else '<p>Retest after reviewing the P01–P24 failures. The fresh comparison preserves the original runs.</p>' if registered
           else '<p>Retest after reviewing F09 and F10.</p>')
        + f'<p><strong>{len(improvements)} improvements · {len(regressions)} regressions</strong></p>'
        + _table(("Measure", before_title, after_title), summary_rows) + '</section>'
        + f'<section><h2>Case outcomes</h2><nav class="filters">{" ".join(nav)}</nav>'
        + (_table(("Case", "Expected", before_title, after_title, "Result"), rows)
           if rows else "<p>No cases match this filter.</p>") + '</section>' + detail + '</main></html>'
    )

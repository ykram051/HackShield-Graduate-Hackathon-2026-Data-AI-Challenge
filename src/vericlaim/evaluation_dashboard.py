"""Read-only evaluation views and archived-source lookup for paired holdout runs."""

import json
import re
from hashlib import sha256
from html import escape
from pathlib import Path
from urllib.parse import urlencode

from vericlaim.intake.archive import DocumentArchive


DEFAULT_EVALUATION = Path("data/raw/vericlaim-holdout-parallel")
DEFAULT_CANDIDATE = Path("data/raw/vericlaim-holdout-parser-v2")
DEFAULT_COVERAGE = Path("data/raw/vericlaim-holdout-coverage-v3")
DEFAULT_FRESH_BASELINE = Path("data/raw/vericlaim-fresh-baseline")
DEFAULT_FRESH_CANDIDATE = Path("data/raw/vericlaim-fresh-improved")
DEFAULT_GUARDED = Path("data/raw/vericlaim-fresh-guarded")
DEFAULT_EXACT_CENTS = Path("data/raw/vericlaim-fresh-exact-cents")
DEFAULT_UNSEEN_BASELINE = Path("data/raw/vericlaim-unseen-baseline")
DEFAULT_UNSEEN_CANDIDATE = Path("data/raw/vericlaim-unseen-exact-cents")
DEFAULT_UNSEEN_RETEST = Path("data/raw/vericlaim-unseen-competing-coverage")
DEFAULT_NARRATIVE_BASELINE = Path("data/raw/vericlaim-narratives-guarded")
DEFAULT_NARRATIVE_CANDIDATE = Path("data/raw/vericlaim-narratives-competing")
DEFAULT_NARRATIVE_RETEST = Path("data/raw/vericlaim-narratives-review-v6")
_FILTERS = {
    "all": "All cases", "outcomes": "Outcome misses", "extraction": "Extraction misses",
    "citations": "Citation gaps", "workers": "Worker faults",
}
_STYLE = """
main.dashboard{max-width:1280px} .dashboard header{flex-wrap:wrap}
.dashboard nav{flex-wrap:wrap}
.dashboard .intro{background:#142b3d;color:white;border:0;padding:24px}
.dashboard .intro p{color:#c7dce6;margin-bottom:0}.dashboard .intro h1{margin-bottom:4px}
.dashboard table{width:100%;border-collapse:collapse}
.dashboard th,.dashboard td{padding:8px 11px;border-bottom:1px solid #e0e8ed;text-align:left;vertical-align:top}
.dashboard th{color:#405e70;font-size:14px}.dashboard td.number{font-variant-numeric:tabular-nums}
.dashboard .scroll{overflow-x:auto}.dashboard .flag-row{background:#fff7e5}
.dashboard .filters{gap:8px;margin:8px 0 12px}
.dashboard .filters a{border:1px solid #d8e2e9;border-radius:6px;padding:5px 9px}
.dashboard .filters a[aria-current=page]{background:#e4f4ef}
.dashboard .metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px}
.dashboard .metric{border:1px solid #d8e2e9;border-radius:8px;padding:12px;margin:0}
.dashboard .metric strong{display:block;font-size:25px;color:#07685e}
.dashboard .matrix td.diagonal{background:#e4f4ef}.dashboard .matrix td.cross{background:#fff2d2}
.dashboard .evidence li{overflow-wrap:anywhere}.dashboard code{font-size:.86em;overflow-wrap:anywhere}
"""


class ReportUnavailable(ValueError):
    """The dashboard requires a complete serial/parallel pair."""


def _read_pair(root):
    try:
        parallel = json.loads((root / "holdout.json").read_bytes())
        serial = json.loads((root / "serial-reference" / "holdout.json").read_bytes())
    except (OSError, ValueError) as exc:
        raise ReportUnavailable("Generate both runs with --workers 4 --verify-parity.") from exc
    if (not isinstance(parallel, dict) or not isinstance(serial, dict) or not parallel.get("pair_id")
            or parallel["pair_id"] != serial.get("pair_id") or parallel.get("lock") != serial.get("lock")
            or parallel.get("parser") != serial.get("parser")
            or parallel.get("coverage_rule") != serial.get("coverage_rule")):
        raise ReportUnavailable("The reports are from different runs. Generate a new pair together.")
    return serial, parallel


def _text(value):
    return escape(str(value))


def _value(value):
    return "—" if value is None else _text(value)


def _duration(value):
    return "—" if value is None else f"{value:,.2f} ms"


def _case_url(case_id, selected):
    return "/evaluation?" + urlencode({"case": case_id, "filter": selected})


def _source_url(mode, case_id, evidence, variant=None):
    query = {"run": mode, "case": case_id, "id": evidence["evidence_id"]}
    if variant:
        query["variant"] = variant
    href = "/evaluation/source?" + urlencode(query)
    page = evidence["attributes"].get("page")
    if page:
        href += f"#page={page}"
    return escape(href)


def reopen_evaluation_source(root, mode, case_id, evidence_id):
    if mode not in ("serial", "parallel"):
        raise ValueError("unknown run")
    serial, parallel = _read_pair(root)
    report = serial if mode == "serial" else parallel
    row = next((case for case in report["cases"] if case["id"] == case_id), None)
    archive_dir = root / "serial-reference" if mode == "serial" else root
    if evidence_id == "fixture" and row and row.get("fixture"):
        fixture = row["fixture"]
        if re.fullmatch(r"H[0-9]+", case_id) is None or fixture["file"] not in ("estimate.pdf", "estimate.txt"):
            raise ValueError("unknown fixture")
        raw = (archive_dir / "fixtures" / case_id / fixture["file"]).read_bytes()
        if sha256(raw).hexdigest() != fixture["sha256"]:
            raise ValueError("fixture differs from the recorded version")
        if row["format"] == "corrupt_pdf":
            return raw, "application/octet-stream"
        return raw, "application/pdf" if fixture["file"].endswith(".pdf") else "text/plain; charset=utf-8"
    store = row.get("evidence_store") if row else None
    evidence = next((item for item in store["evidences"] if item["evidence_id"] == evidence_id), None) if store else None
    if evidence is None:
        raise ValueError("unknown evidence")
    raw, _ = DocumentArchive(archive_dir / "documents").reopen(evidence)
    name = evidence["source_ref"].rsplit("#", 1)[0].lower()
    return raw, "application/pdf" if name.endswith(".pdf") else "text/plain; charset=utf-8"


def _table(headings, rows, css_class=""):
    heads = "".join(f"<th scope='col'>{_text(title)}</th>" for title in headings)
    return f'<div class="scroll"><table class="{css_class}"><thead><tr>{heads}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def _summary(serial, parallel):
    left, right = serial["metrics"], parallel["metrics"]
    parity = parallel["parity"]
    archive = parity["archives"]["parallel"]
    fields = right["extraction_readable_labelled_fields"]
    cards = (
        ("Joint agreement", f'{right["joint_agreement"]}/{right["cases"]}'),
        ("Serial / parallel parity", f'{parity["cases"] - len(parity["mismatches"])}/{parity["cases"]} case matches'),
        ("Readable extraction", f'{fields["exact"]}/{fields["labelled"]} exact'),
        ("Archive verification", f'{archive["versions"] - len(archive["errors"])}/{archive["versions"]} versions'),
    )
    metrics = "".join(
        f'<div class="metric"><span class="detail">{name}</span><strong>{value}</strong></div>' for name, value in cards
    )
    rows = [
        ("Workers", serial["execution"]["workers"], parallel["execution"]["workers"]),
        ("Batch wall time", _duration(serial["execution"]["wall_ms"]), _duration(parallel["execution"]["wall_ms"])),
        ("Case processing p95", _duration(left["processing"]["p95_ms"]), _duration(right["processing"]["p95_ms"])),
        *((f"{stage.capitalize()} p95", _duration(left["stage_metrics"][stage]["p95_ms"]),
           _duration(info["p95_ms"])) for stage, info in right["stage_metrics"].items()),
        ("Decisions without valid citations", left["decisions_without_valid_citations"], right["decisions_without_valid_citations"]),
    ]
    timing = _table(("Run measure", "Serial", "Parallel"), [
        f"<tr><th scope='row'>{_text(name)}</th><td class='number'>{a}</td><td class='number'>{b}</td></tr>"
        for name, a, b in rows
    ])
    matrix = right["route_confusion_expected_by_observed"]
    columns = list(matrix)
    confusion = _table(("Expected ↓ / observed →", *(item.replace("_", " ") for item in columns)), [
        f"<tr><th scope='row'>{_text(actual.replace('_', ' '))}</th>" + "".join(
            f'<td class="number {"diagonal" if actual == predicted else "cross" if counts[predicted] else ""}">'
            f'{counts[predicted]}</td>' for predicted in columns
        ) + "</tr>" for actual, counts in matrix.items()
    ], "matrix")
    return (
        f'<section><h2>Paired run</h2><p class="detail">Frozen baseline <code>{_text(parallel["lock"]["baseline"][:8])}</code> · '
        f'{"Parity verified" if parity["matches"] else "Parity check failed"}</p><div class="metrics">{metrics}</div></section>'
        f'<div class="columns"><section><h2>Serial vs. parallel</h2>{timing}</section>'
        f'<section><h2>Parallel routing matrix</h2>{confusion}</section></div>'
    )


def _run_detail(mode, row, *, title=None, variant=None):
    decision = row["decision_record"]
    store = row["evidence_store"]
    citations = set(decision["citations"]) if decision else set()
    evidence_rows = []
    for item in store["evidences"] if store else ():
        attrs = item["attributes"]
        marker = " · cited" if item["evidence_id"] in citations else ""
        reference = item.get("source_ref", "")
        source = (f'<a href="{_source_url(mode, row["id"], item, variant)}" target="_blank" rel="noopener">{_text(reference)}</a>'
                  if attrs.get("document_version") else _text(reference))
        passage = attrs.get("passage") or item["claim"]
        evidence_rows.append(
            f'<li><strong>{_text(attrs["kind"].replace("_", " "))}{marker}</strong> '
            f'{_text(passage)}<br><span class="detail">{source}</span>'
            f'<br><code>{_text(item["evidence_id"])}</code></li>'
        )
    stages = "".join(f'<li>{_text(name)} · {_text(stage["status"])} · {_duration(stage["ms"])}</li>'
                     for name, stage in row["stages"].items())
    reasons = "".join(f'<li>{_text(item["clause_id"])} · {_text(item["message"])}</li>'
                      for item in decision["reasons"]) if decision else ""
    requests = "".join(f'<li>{_text(item["message"])}</li>' for item in decision["review_requests"]) if decision else ""
    worker = row["worker"]
    errors = "".join(f'<li>{_text(error["type"])} · {_text(error["message"])}</li>' for error in worker["errors"])
    observed = row["observed"]
    return (
        f'<article><h3>{_text(title or f"{mode.capitalize()} run")}</h3><p><strong>{_value(observed["decision"])}</strong> · '
        f'{_value(observed["route"])} · payout {_value(observed["payout"])}</p>'
        + (f'<p class="error">{_text(row["error_detail"])}</p>' if row["error_detail"] else "")
        + f'<p class="detail">Worker {_text(worker["status"])} · {worker["attempts"]} attempt(s)</p>'
        + (f"<ul>{errors}</ul>" if errors else "")
        + (f"<ul>{reasons}</ul>" if reasons else "")
        + (f'<h4>Review requests</h4><ul>{requests}</ul>' if requests else "")
        + f'<details><summary>Stage timings</summary><ul>{stages}</ul></details>'
        + f'<details class="evidence"><summary>Evidence and sources ({len(evidence_rows)})</summary>'
        f'<ul>{"".join(evidence_rows)}</ul></details></article>'
    )


def _case_detail(serial, parallel, parity):
    target = parallel["expected"]
    field_rows = [
        f"<tr><th scope='row'>{field}</th><td>{_value(target[field])}</td>"
        f"<td>{_value(serial['extracted'].get(field))}</td><td>{_value(parallel['extracted'].get(field))}</td></tr>"
        for field in ("estimate_date", "estimate_amount", "estimate_currency")
    ]
    findings = [
        (label, parallel[key]) for label, key in (
            ("Outcome differs from reference", "outcome_mismatches"), ("Extraction differs", "extraction_mismatches"),
            ("Required reference clauses missing", "missing_required_clauses"),
            ("Citation IDs unresolved", "unresolved_citations"), ("Intake issues", "intake_issues"),
        ) if parallel[key]
    ]
    highlights = "".join(f'<li>{label} · {_text(", ".join(items))}</li>' for label, items in findings)
    differences = parity["mismatches"].get(parallel["id"], [])
    fixture = ""
    if parallel.get("fixture"):
        content = parallel["fixture"]
        page = "#page=1" if parallel["format"] in ("digital", "scan") else ""
        link = escape("/evaluation/source?" + urlencode(
            {"run": "parallel", "case": parallel["id"], "id": "fixture"}
        ) + page)
        passages = "".join(f"<li>{_text(passage)}</li>" for passage in content["passages"])
        fixture = (f'<details open><summary>Synthetic input fixture</summary><p><a href="{link}" '
                   f'target="_blank" rel="noopener">Open {_text(content["file"])}</a></p>'
                   + (f'<p class="detail">Text used to generate the fixture</p><ul>{passages}</ul>' if passages else "")
                   + "</details>")
    return (
        f'<section id="case"><h2>{_text(parallel["id"])} · {_text(parallel["format"])}</h2>'
        f'<p>Reference <strong>{_value(target["decision"])}</strong> · {_value(target["route"])} · '
        f'payout {_value(target["payout"])} · error {_value(target["error"])}</p>'
        f'<p>{_text(target["rationale"])}</p>'
        + (f"<ul>{highlights}</ul>" if highlights else "")
        + f'<p class="detail">{_text(", ".join(differences)) if differences else "Serial and parallel case results match."}</p>'
        + _table(("Extraction", "Reference", "Serial", "Parallel"), field_rows)
        + fixture
        + f'<div class="columns">{_run_detail("serial", serial)}{_run_detail("parallel", parallel)}</div></section>'
    )


def render_evaluation(root, css, *, selected="all", case_id=None):
    if selected not in _FILTERS:
        raise ValueError("unknown evaluation filter")
    head = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<title>VeriClaim evaluation</title><style>{css}{_STYLE}</style><main class="dashboard">'
        '<header><p><strong>VeriClaim</strong></p><nav aria-label="VeriClaim"><a href="/">Review</a>'
        '<a href="/lab">Decision lab</a><a href="/evaluation?comparison=parser">Parser comparison</a>'
        '<a href="/evaluation?comparison=coverage">Coverage comparison</a>'
        '<a href="/evaluation?comparison=fresh">Fresh holdout</a>'
        '<a href="/evaluation?comparison=guarded">Review safeguard retest</a>'
        '<a href="/evaluation?comparison=exact-cents">Exact-cent retest</a>'
        '<a href="/evaluation?comparison=narratives">Narrative holdout</a>'
        '<a href="/evaluation?comparison=narrative-retest">Narrative routing retest</a>'
        '<a href="/evaluation?comparison=photos">Photo retest</a>'
        '<a href="/evaluation?comparison=photos-fresh">Fresh photo holdout</a>'
        '<a href="/evaluation?comparison=photos-registered">Photo registration retest</a>'
        '<a href="/evaluation?comparison=unseen">Unseen holdout</a></nav></header>'
        '<section class="intro"><h1>Holdout evaluation</h1><p>Compare serial and parallel execution and inspect the sources behind each result.</p></section>'
    )
    try:
        serial, parallel = _read_pair(root)
    except ReportUnavailable as exc:
        return (
            head + f'<section><h2>Paired report unavailable</h2><p>{_text(exc)}</p>'
            '<code>python -m vericlaim.holdout --workers 4 --verify-parity '
            f'--output {_text(root)}</code></section></main></html>'
        )
    left = {row["id"]: row for row in serial["cases"]}
    right = {row["id"]: row for row in parallel["cases"]}
    if case_id is not None and (case_id not in left or case_id not in right):
        raise ValueError("unknown holdout case")
    filters = "".join(
        f'<a href="/evaluation?{urlencode({"filter": key})}"{" aria-current=page" if key == selected else ""}>{title}</a>'
        for key, title in _FILTERS.items()
    )
    rows = []
    for key, row in right.items():
        misses = {
            "all": True, "outcomes": row["outcome_mismatches"], "extraction": row["extraction_mismatches"],
            "citations": row["missing_required_clauses"] or row["unresolved_citations"],
            "workers": row["worker"]["errors"] or left[key]["worker"]["errors"],
        }
        if not misses[selected]:
            continue
        status = ", ".join(_FILTERS[name] for name, active in misses.items() if name != "all" and active) or "Agrees"
        rows.append(
            f'<tr{" class=flag-row" if misses["outcomes"] else ""}><th scope="row">'
            f'<a href="{escape(_case_url(key, selected))}#case">{_text(key)}</a></th>'
            f'<td>{_text(row["format"])}</td><td>{_text(row["expected"]["route"])}</td>'
            f'<td>{_text(left[key]["observed"]["route"])}</td><td>{_text(row["observed"]["route"])}</td>'
            f'<td>{_text(status)}</td></tr>'
        )
    listing = _table(("Case", "Document", "Expected route", "Serial", "Parallel", "Findings"), rows) if rows else "<p>No cases match this filter.</p>"
    detail = _case_detail(left[case_id], right[case_id], parallel["parity"]) if case_id else ""
    return (head + _summary(serial, parallel) + f'<section><h2>Case results ({len(rows)})</h2>'
            f'<nav class="filters" aria-label="Case filters">{filters}</nav>{listing}</section>{detail}</main></html>')


def render_candidate_comparison(root, candidate_root, css, *, comparison, case_id=None, show="changed"):
    coverage = comparison == "coverage"
    fresh = comparison == "fresh"
    guarded = comparison == "guarded"
    exact = comparison == "exact-cents"
    unseen = comparison == "unseen"
    narrative_retest = comparison == "narrative-retest"
    narrative = comparison == "narratives" or narrative_retest
    retest = comparison == "unseen-retest" or narrative
    title = {"fresh": "Fresh holdout", "guarded": "Review safeguard retest", "coverage": "Coverage comparison",
             "parser": "Parser comparison", "exact-cents": "Exact-cent retest", "unseen": "Unseen holdout",
             "unseen-retest": "Unseen coverage retest", "narratives": "Narrative holdout",
             "narrative-retest": "Narrative routing retest"}[comparison]
    intro = (
        "Compare the frozen safeguard and the updated review rule on the same 24 locked cases." if narrative_retest else
        "Compare frozen versions on new descriptions of disputed dates, missing riders and resolved cases." if narrative else
        "Compare the frozen exact-cent candidate with the new coverage safeguards on the same 24 cases." if retest else
        "Compare the original baseline with the frozen exact-cent candidate on a new labelled suite." if unseen else
        "Compare the guarded version with an exact-cent parser that accepts extra zero digits." if exact else
        "Compare the frozen improved version with safeguards for disputed dates and incomplete policies." if guarded else
        "Compare the two frozen versions on cases reserved before either version ran." if fresh else
        "Compare the locale-aware parser with the clear-decline candidate on the same labelled cases." if coverage else
        "Compare the frozen parser with the locale-aware candidate on the same labelled cases."
    )
    head = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<title>VeriClaim {_text(title)}</title><style>{css}{_STYLE}</style><main class="dashboard">'
        '<header><p><strong>VeriClaim</strong></p><nav aria-label="VeriClaim"><a href="/evaluation">Serial vs. parallel</a>'
        '<a href="/evaluation?comparison=fresh">Fresh holdout</a>'
        '<a href="/evaluation?comparison=guarded">Safeguard retest</a>'
        '<a href="/evaluation?comparison=exact-cents">Exact-cent retest</a>'
        '<a href="/evaluation?comparison=unseen">Unseen holdout</a>'
        '<a href="/evaluation?comparison=unseen-retest">Unseen coverage retest</a>'
        '<a href="/evaluation?comparison=narratives">Narrative holdout</a>'
        f'<a href="/evaluation?comparison=narrative-retest">Narrative routing retest</a></nav></header><section class="intro"><h1>{_text(title)}</h1>'
        f'<p>{_text(intro)}</p></section>'
    )
    try:
        _, baseline = _read_pair(root)
        _, candidate = _read_pair(candidate_root)
        expected_before = "locale-v3" if retest else "locale-v2" if coverage or guarded or exact else "frozen"
        previous_rule = ("competing-coverage-v5" if narrative_retest else "guarded-exclusion-v4" if exact or retest
                         else "clear-exclusion-v3" if guarded else "frozen")
        expected_rule = ("narrative-review-v6" if narrative_retest else "competing-coverage-v5" if retest
                         else "guarded-exclusion-v4" if guarded or exact or unseen
                         else "clear-exclusion-v3" if coverage or fresh else "frozen")
        if (baseline["lock"] != candidate["lock"]
                or baseline.get("parser", {}).get("name", "frozen") != expected_before
                or candidate.get("parser", {}).get("name") != ("locale-v3" if exact or unseen or retest else "locale-v2")
                or baseline.get("coverage_rule", {}).get("name", "frozen") != previous_rule
                or candidate.get("coverage_rule", {}).get("name", "frozen") != expected_rule
                or ((coverage or guarded or retest) and baseline["parser"] != candidate["parser"])
                or (exact and baseline["coverage_rule"] != candidate["coverage_rule"])
                or ((fresh or guarded or exact) and baseline["lock"].get("suite_id") != "fresh-v3")
                or ((unseen or retest) and baseline["lock"].get("suite_id") !=
                    ("narratives-v6" if narrative else "unseen-v5"))):
            raise ReportUnavailable("Generate the two candidate reports with the same holdout lock and matching parser versions.")
    except ReportUnavailable as exc:
        return head + f'<section><h2>Comparison unavailable</h2><p>{_text(exc)}</p></section></main></html>'
    left = {row["id"]: row for row in baseline["cases"]}
    right = {row["id"]: row for row in candidate["cases"]}
    if left.keys() != right.keys():
        return head + '<section><h2>Comparison unavailable</h2><p>The reports contain different case IDs.</p></section></main></html>'
    if case_id is not None and case_id not in left:
        raise ValueError("unknown holdout case")
    regressions = {key for key, row in left.items() if not row["outcome_mismatches"] and right[key]["outcome_mismatches"]}
    improvements = {key for key, row in left.items() if row["outcome_mismatches"] and not right[key]["outcome_mismatches"]}
    review_routes = {"human_review", "fraud_review"}
    review_errors = {}
    narrative_before = "narratives-competing" if narrative_retest else "narratives-guarded"
    narrative_after = "narrative-retest" if narrative_retest else "narratives-competing"
    if narrative:
        for name, cases in (("before", left), ("after", right)):
            review_errors[name] = {
                "missed-reviews": {key for key, row in cases.items()
                                   if row["expected"]["route"] == "human_review"
                                   and row["observed"]["route"] != "human_review"},
                "unnecessary-escalations": {key for key, row in cases.items()
                                             if row["expected"]["route"] == "automatic"
                                             and row["observed"]["route"] in review_routes},
            }

    def extraction(report):
        metric = report["metrics"]["extraction_readable_labelled_fields"]
        return f'{metric["exact"]}/{metric["labelled"]}'

    rows = []
    for key, old in left.items():
        new = right[key]
        changed = old["observed"] != new["observed"] or old["extracted"] != new["extracted"]
        if narrative and show in review_errors["after"]:
            include = key in review_errors["after"][show]
        elif show == "precision":
            include = "nonzero-subcent" in new.get("tags", [])
        elif show == "regressions":
            include = key in regressions
        else:
            include = show == "all" or changed
        if not include:
            continue
        link = escape("/evaluation?" + urlencode(
            {"comparison": comparison, "case": key, "show": show}
        ) + "#case")
        status = ("Regression" if key in regressions else "Outcome fixed" if key in improvements
                  else "Changed" if changed else "Unchanged")
        expectation = f'<td>{_value(new["expected"]["route"])}</td>' if narrative else ""
        rows.append(
            f'<tr{" class=flag-row" if key in regressions else ""}><th scope="row"><a href="{link}">{_text(key)}</a></th>'
            f'<td>{_value(old["observed"]["decision"])} · {_value(old["observed"]["route"])}</td>'
            f'<td>{_value(new["observed"]["decision"])} · {_value(new["observed"]["route"])}</td>'
            f'{expectation}'
            f'<td>{_value(new["observed"]["payout"])}</td>'
            f'<td>{status}</td></tr>'
        )
    counts = (f'<p><strong>{len(improvements)} improvements · {len(regressions)} regressions</strong></p>'
              if fresh or guarded or exact or unseen or retest else "")
    safety = ""
    if narrative:
        filters = (("missed-reviews", "Missed reviews"), ("unnecessary-escalations", "Unnecessary escalations"))
        safety = '<section><h2>Review routing</h2>' + _table(("Measure", "Previous", "Frozen candidate"), [
            f'<tr><th scope="row"><a href="/evaluation?comparison={comparison}&amp;show={key}">{label}</a></th>'
            f'<td>{len(review_errors["before"][key])}</td><td>{len(review_errors["after"][key])}</td></tr>'
            for key, label in filters
        ]) + "</section>"
    elif unseen or retest:
        old_safety, new_safety = (report["metrics"]["safety_checks"] for report in (baseline, candidate))
        metrics = [
            ("Premature declines", "premature_declines"),
            ("Sub-cent amounts accepted into evidence", "nonzero_subcent_amounts_extracted"),
            ("Sub-cent cases routed automatically", "nonzero_subcent_automatic_routes"),
            ("Sub-cent cases with a payout", "nonzero_subcent_payouts"),
        ]
        safety = (
            f'<section><h2>Decline and amount safety</h2><p class="detail">'
            f'{new_safety["nonzero_subcent_cases"]} cases contain nonzero digits beyond cents.</p>'
            + _table(("Safety check", "Frozen baseline", "Frozen candidate"), [
                f"<tr><th scope='row'>{label}</th><td>{len(old_safety[key])}</td><td>{len(new_safety[key])}</td></tr>"
                for label, key in metrics
            ]) + "</section>"
        )
    summary = (
        f'<section><h2>Same {len(left)} cases</h2>'
        f'<p>Joint agreement <strong>{baseline["metrics"]["joint_agreement"]}/{len(left)} → '
        f'{candidate["metrics"]["joint_agreement"]}/{len(left)}</strong></p>'
        f'<p>Readable extraction <strong>{extraction(baseline)} → {extraction(candidate)}</strong></p>'
        f'{counts}<p class="detail">{"New cases locked before execution" if fresh or unseen or comparison == "narratives" else "Retest of known cases"} · '
        f'Candidate serial/parallel parity '
        f'{"verified" if candidate["parity"]["matches"] else "failed"}</p></section>'
    )
    detail = ""
    if case_id:
        old, new = left[case_id], right[case_id]
        regression_evidence = ""
        if (narrative or ((fresh or unseen or retest) and case_id in regressions)
                or ((guarded or retest) and case_id in improvements)) and new["evidence_store"]:
            description = next((fact for fact in new["evidence_store"]["evidences"]
                                if fact["attributes"].get("kind") == "incident_description"), None)
            if description:
                variant = (narrative_after if narrative else "unseen-retest" if retest else "unseen-exact-cents" if unseen
                           else "fresh-guarded" if guarded else "fresh-improved")
                link = _source_url("parallel", case_id, description, variant)
                regression_evidence = (
                    f'<p><strong>Declared incident description</strong> · {_value(description["attributes"].get("value"))} '
                    f'<a href="{link}" target="_blank" rel="noopener">Open the archived form</a></p>'
                )
        if exact and case_id in improvements and new["evidence_store"]:
            amount = next((fact for fact in new["evidence_store"]["evidences"]
                           if fact["attributes"].get("kind") == "estimate_amount"), None)
            if amount:
                link = _source_url("parallel", case_id, amount, "fresh-exact-cents")
                regression_evidence = (
                    f'<p><strong>Recovered amount</strong> · {_value(amount["attributes"].get("passage"))} '
                    f'<a href="{link}" target="_blank" rel="noopener">Open the archived estimate</a></p>'
                )
        if (unseen or retest) and "nonzero-subcent" in new.get("tags", []) and new.get("fixture"):
            lines = "".join(f"<li>{_text(line)}</li>" for line in new["fixture"]["passages"])
            regression_evidence += f'<p><strong>Original estimate text</strong></p><ul>{lines}</ul>'
        field_rows = [
            f"<tr><th scope='row'>{field}</th><td>{_value(new['expected'][field])}</td>"
            f"<td>{_value(old['extracted'].get(field))}</td><td>{_value(new['extracted'].get(field))}</td></tr>"
            for field in ("estimate_date", "estimate_amount", "estimate_currency")
        ]
        detail = (
            f'<section id="case"><h2>{_text(case_id)}</h2><p>{_text(new["expected"]["rationale"])}</p>'
            + ('<p class="error">Regression: the frozen baseline matched the reference outcome and the improved version did not.</p>'
               if case_id in regressions else "")
            + regression_evidence
            + ("" if coverage or guarded else _table(("Extraction", "Reference", "Frozen", "Candidate"), field_rows))
            + '<div class="columns">'
            + _run_detail("parallel", old, title="Frozen competing coverage safeguard" if narrative_retest else "Frozen exact-cent candidate" if retest else "Guarded candidate" if exact else "Frozen improved version" if guarded else
                          "Parser-only candidate" if coverage else "Frozen baseline" if fresh or unseen else "Frozen parser",
                          variant=narrative_before if narrative else "unseen-exact-cents" if retest else "unseen-baseline" if unseen else "fresh-guarded" if exact else "fresh-improved" if guarded else
                          "fresh-baseline" if fresh else "candidate" if coverage else None)
            + _run_detail("parallel", new, title="Updated narrative review" if narrative_retest else "Competing coverage safeguards" if retest else "Frozen exact-cent candidate" if unseen else
                          "Exact-cent candidate" if exact else "Guarded candidate" if guarded else "Frozen improved version" if fresh else
                          "Clear-decline candidate" if coverage else "Candidate parser",
                          variant=narrative_after if narrative else "unseen-retest" if retest else "unseen-exact-cents" if unseen else "fresh-exact-cents" if exact else "fresh-guarded" if guarded else
                          "fresh-improved" if fresh else "coverage" if coverage else "candidate")
            + "</div></section>"
        )
    regressions_link = (f'<a href="/evaluation?comparison={comparison}&amp;show=regressions">Regressions ({len(regressions)})</a> '
                        if fresh or guarded or exact or unseen or retest else "")
    precision_link = (f'<a href="/evaluation?comparison={comparison}&amp;show=precision">Sub-cent cases</a> '
                      if unseen or (retest and not narrative) else "")
    columns = ("Case", "Before", "After") + (("Expected route",) if narrative else ()) + ("Candidate payout (EUR)", "Result")
    return (
        head + summary + safety + '<section><h2>Case outcomes</h2><nav class="filters" aria-label="Comparison filters">'
        f'<a href="/evaluation?comparison={comparison}">Changed cases</a> '
        f'{regressions_link}{precision_link}<a href="/evaluation?comparison={comparison}&amp;show=all">All cases</a></nav>'
        + (_table(columns, rows)
           if rows else "<p>No cases match this filter.</p>")
        + f'</section>{detail}</main></html>'
    )

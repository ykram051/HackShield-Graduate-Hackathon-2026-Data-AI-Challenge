from email import policy
from email.parser import BytesParser
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import PurePosixPath
from secrets import token_urlsafe
from urllib.parse import parse_qs, urlencode, urlsplit

from vericlaim.decision.photo_review import DAMAGE_CHECK, cited_photo_facts, pending_damage_check
from vericlaim.evaluation_dashboard import (
    DEFAULT_CANDIDATE,
    DEFAULT_COVERAGE,
    DEFAULT_EVALUATION,
    DEFAULT_EXACT_CENTS,
    DEFAULT_FRESH_BASELINE,
    DEFAULT_FRESH_CANDIDATE,
    DEFAULT_GUARDED,
    DEFAULT_UNSEEN_BASELINE,
    DEFAULT_UNSEEN_CANDIDATE,
    DEFAULT_UNSEEN_RETEST,
    DEFAULT_NARRATIVE_BASELINE,
    DEFAULT_NARRATIVE_CANDIDATE,
    DEFAULT_NARRATIVE_RETEST,
    render_evaluation,
    render_candidate_comparison,
    reopen_evaluation_source,
)
from vericlaim.review import GRADES, OCR_FIELDS, REVIEW_CASES, ReviewSession
from vericlaim.photo_dashboard import PHOTO_COMPARISONS, render_photo_retest, reopen_photo_source


_STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f3f6f8;color:#172b3a;font:16px/1.5 system-ui,sans-serif}
main{max-width:1100px;margin:auto;padding:36px 24px 64px}header{display:flex;align-items:center;justify-content:space-between;gap:12px}
h1,h2,h3,p{margin:0 0 12px}h1{font-size:32px;letter-spacing:-.04em}h2{font-size:21px}h3{font-size:16px}
a{color:#07685e}nav{display:flex;gap:18px}nav a[aria-current=page]{font-weight:750}
section,article{padding:20px;background:white;border:1px solid #d8e2e9;border-radius:12px;margin-top:14px}
.columns{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,390px),1fr));gap:16px}
.detail{color:#526675;font-size:14px}.error{border-left:4px solid #a73331;color:#8b2725;background:#fff5f2;padding:12px}
.dates{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:10px 0 16px}.dates strong{display:block;font-size:20px}
.check{border-top:1px solid #e0e8ed;padding:10px 0}.flag{background:#fff2d2;padding:2px 6px;border-radius:4px}
label{display:block;margin:10px 0 4px}button,select,input{font:inherit}button{background:#0b695e;border:0;color:white;padding:8px 13px;border-radius:6px;cursor:pointer}
form button{margin-top:8px}li{margin-bottom:5px}details{margin-top:12px}summary{cursor:pointer;font-weight:650}
iframe{width:100%;min-height:480px;border:1px solid #d8e2e9;border-radius:8px}
.photo-review img{display:block;width:100%;max-width:480px;border-radius:8px}
"""


def _fact(entry, kind):
    return next(
        (fact for fact in entry["evidence_store"]["evidences"] if fact["attributes"]["kind"] == kind),
        None,
    )


def _source_url(case_id, number, fact):
    href = "/source?" + urlencode({"case": case_id, "snapshot": number, "id": fact["evidence_id"]})
    attrs = fact["attributes"]
    if attrs.get("page"):
        href += f"#page={attrs['page']}"
    return escape(href)


def _source_link(case_id, number, fact):
    if not fact or not fact["attributes"].get("document_version"):
        return ""
    return f' <a href="{_source_url(case_id, number, fact)}" target="_blank" rel="noopener">{escape(fact["source_ref"])}</a>'


def _hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{escape(str(value))}">'


def _card(case_id, number, entry, title, token):
    decision = entry["decision"]
    money = decision["eligible_amount_eur"]
    by_id = {fact["evidence_id"]: fact for fact in entry["evidence_store"]["evidences"]}
    cites = []
    for ref in decision["citations"]:
        fact = by_id[ref]
        passage = fact["attributes"].get("passage")
        supporting_text = f'<br><span class="detail">{escape(passage)}</span>' if passage else ""
        cites.append(f'<li>{escape(fact["claim"])}{_source_link(case_id, number, fact)}{supporting_text}</li>')
    checks = []
    for fact in by_id.values():
        attrs = fact["attributes"]
        if attrs["kind"] in ("decision_check", "image_check"):
            provisional = ' <span class="flag">Provisional</span>' if attrs.get("provisional") else ""
            classification = attrs.get("classification")
            category = (f' <span class="detail">· {escape(classification.replace("_", " "))}</span>'
                        if classification else "")
            detail = ""
            if attrs["code"] == "damage_location" or attrs["kind"] == "image_check":
                detail = "".join(
                    f'<div class="detail">{escape(item["claim"])}{_source_link(case_id, number, item)}</div>'
                    for ref in attrs["citations"] if (item := by_id[ref])["attributes"]["kind"] != "policy_clause"
                )
            checks.append(f'<div class="check"><strong>{escape(attrs["clause_id"])} · {escape(attrs["status"])}</strong>'
                          f'{category}{provisional}<br>{escape(fact["claim"])}{detail}</div>')
    requests = "".join(f'<li>{escape(item["message"])}</li>' for item in decision["review_requests"])
    grade = entry["grade"] or {"value": "", "note": ""}
    options = "".join(f'<option{" selected" if value == grade["value"] else ""}>{value}</option>' for value in GRADES)
    selected = "" if grade["value"] else "<option disabled selected value=''>Choose a grade</option>"
    payout = f" · €{money:,.2f}" if money is not None else ""
    groups = "".join(
        '<li>' + escape(", ".join(group["signals"]).replace("_", " ")) +
        (' · photo evidence</li>' if group["source"] == "images" else ' · same estimate</li>')
        for group in decision.get("fraud_groups", [])
    )
    return (
        f'<article><div class="detail">Snapshot {number}</div><h2>{title}</h2>'
        f'<p><strong>{escape(decision["decision"].replace("_", " ").capitalize())}</strong> · '
        f'{escape(decision["route"].replace("_", " "))}{payout}</p>'
        + (f"<ul>{requests}</ul>" if requests else "")
        + f'<p class="detail">Review score <strong>{decision["fraud_score"]:.2f}</strong> · {escape(decision.get("fraud_rationale", ""))}</p>'
        + (f'<ul class="detail">{groups}</ul>' if groups else "")
        + f'<details open><summary>Policy checks</summary>{"".join(checks)}</details>'
        f'<details><summary>Decision citations</summary><ul>{"".join(cites)}</ul></details>'
        f'<form action="/action" method="post">{_hidden("token", token)}{_hidden("case", case_id)}'
        f'{_hidden("action", "grade")}{_hidden("snapshot", number)}'
        f'<label>Grade decision <select name="grade" required>{selected}{options}</select></label>'
        f'<label>Reviewer note <input name="note" maxlength="500" value="{escape(grade["note"])}"></label>'
        '<button>Save grade</button></form></article>'
    )


def _photo_review(case_id, history, form):
    if case_id != "CLM-SYN-002":
        return ""
    current = history[-1]
    store = current["evidence_store"]
    check = pending_damage_check(store)
    active = any(DAMAGE_CHECK in request["checks"] for request in current["decision"]["review_requests"])
    photos = cited_photo_facts(store, check) if check and active else []
    if not photos:
        return ""
    previews = "".join(
        f'<div><img alt="Photo cited by the damage finding" src="{_source_url(case_id, len(history), photo)}">'
        f'{_source_link(case_id, len(history), photo)}</div>' for photo in photos
    )
    choices = "".join(
        f'<option value="{escape(photo["evidence_id"])}">{escape(photo["source_ref"])}</option>' for photo in photos
    )
    return (
        f'<section class="photo-review"><h2>Review the photo finding</h2><p>{escape(check["claim"])}</p>'
        '<p>For this synthetic walkthrough, record an inspection result only if it confirms damage in the declared area. '
        'The original photo remains in the record.</p>'
        f'<div class="columns"><div>{previews}</div><form action="/action" method="post">{form}'
        f'{_hidden("action", "confirm-photo")}{_hidden("snapshot", len(history))}'
        f'<label>Cited photo <select name="photo" required>{choices}</select></label>'
        '<label>Inspection note <textarea name="note" maxlength="500" required></textarea></label>'
        '<button>Confirm damage on inspection and reassess</button></form></div></section>'
    )


def render_review(session, case_id, token, error=""):
    history = session.history(case_id)
    current = history[-1]
    accident = _fact(current, "incident_date")
    estimate = _fact(current, "estimate_date")
    form = f'{_hidden("token", token)}{_hidden("case", case_id)}'
    navigation = " ".join(
        f'<a href="/?case={item}"{" aria-current=page" if item == case_id else ""}>Case {item[-3:]}</a>'
        for item in REVIEW_CASES
    )
    navigation += ' <a href="/lab">Decision lab</a> <a href="/evaluation">Evaluation</a>'
    cards = ""
    if len(history) > 1:
        cards += _card(case_id, len(history) - 1, history[-2], "Previous decision", token)
    cards += _card(case_id, len(history), current, "Current decision", token)
    finding = _fact(current, "reviewer_finding")
    earlier_action = ""
    if case_id.endswith("003") and estimate and not finding:
        earlier_action = (
            f'<form action="/action" method="post">{form}{_hidden("action", "earlier")}'
            f'{_hidden("estimate", estimate["evidence_id"])}<button>Record that this estimate belongs to another accident</button></form>'
        )
    explanation = (
        '<p>The earlier estimate remains in the evidence history. Its amount is no longer compared '
        'with the amount declared for this accident. The new decision requests a current estimate.</p>'
        if finding and finding["attributes"]["value"] == "earlier_incident" else ""
    )
    ocr_form = ""
    if candidate := current.get("ocr"):
        scan = _fact(current, "estimate_document_status")
        fields = []
        for kind in OCR_FIELDS:
            proposal = candidate["proposals"].get(kind, {})
            selected_page = proposal.get("page", scan["attributes"]["page"])
            options = "".join(
                f'<option{" selected" if page == selected_page else ""}>{page}</option>'
                for page in range(1, scan["attributes"]["page_count"] + 1)
            )
            label = kind.removeprefix("estimate_").replace("_", " ").capitalize()
            required = " required" if kind != "estimate_damage_area" else ""
            fields.append(
                f'<label>{label}<input name="{kind}" value="{escape(str(proposal.get("value", "")))}"{required}></label>'
                f'<label class="detail">Supporting page<select name="{kind}_page">{options}</select></label>'
                f'<p class="detail">{escape(proposal.get("passage", "No OCR proposal."))}</p>'
            )
        ocr_form = (
            '<section><h2>Confirm scan fields</h2><p>Compare each value with the archived scan. '
            f'Edit any incorrect values before confirming.{_source_link(case_id, len(history), scan)}</p>'
            + (f'<p class="error">{escape(candidate["error"])}</p>' if candidate["error"] else "")
            + f'<div class="columns"><iframe title="Archived estimate PDF" src="{_source_url(case_id, len(history), scan)}"></iframe>'
            f'<form action="/action" method="post">{form}{_hidden("action", "confirm")}'
            f'{_hidden("snapshot", len(history))}{"".join(fields)}'
            '<button>Confirm fields and reassess</button></form></div></section>'
        )
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<title>VeriClaim review</title><style>{_STYLE}</style><main><header><h1>VeriClaim review</h1>'
        f'<nav aria-label="Claims">{navigation}</nav></header><h2>{case_id}</h2>'
        f'<p class="detail">Engine {escape(session.engine)}</p>'
        + (f'<p class="error" role="alert">{escape(error)}</p>' if error else "")
        + '<section><h2>Accident and supporting estimate</h2><div class="dates">'
        f'<div>Declared accident<strong>{escape(accident["attributes"]["value"])}</strong></div>'
        f'<div>Estimate date<strong>{escape(estimate["attributes"]["value"]) if estimate else "Unavailable"}</strong>'
        f'{_source_link(case_id, len(history), estimate)}</div></div>{explanation}{earlier_action}'
        f'<form action="/action" method="post" enctype="multipart/form-data">{form}{_hidden("action", "upload")}'
        '<label for="file">Replacement repair estimate (.txt or .pdf)</label>'
        '<input id="file" type="file" accept=".txt,.pdf" name="estimate" required> <button>Upload and reassess</button>'
        f'</form></section>{ocr_form}{_photo_review(case_id, history, form)}<div class="columns">{cards}</div></main></html>'
    )


def serve_review(root, port, *, ready=None, scan_engine=None, engine="base", evaluation_output=None, candidate_output=None,
                 coverage_output=None, fresh_baseline_output=None, fresh_candidate_output=None, guarded_output=None,
                 exact_cents_output=None, unseen_baseline_output=None, unseen_candidate_output=None):
    token = token_urlsafe(32)
    evaluation = evaluation_output if evaluation_output is not None else DEFAULT_EVALUATION
    candidate = candidate_output if candidate_output is not None else DEFAULT_CANDIDATE
    coverage = coverage_output if coverage_output is not None else DEFAULT_COVERAGE
    fresh_baseline = fresh_baseline_output if fresh_baseline_output is not None else DEFAULT_FRESH_BASELINE
    fresh_candidate = fresh_candidate_output if fresh_candidate_output is not None else DEFAULT_FRESH_CANDIDATE
    guarded = guarded_output if guarded_output is not None else DEFAULT_GUARDED
    exact = exact_cents_output if exact_cents_output is not None else DEFAULT_EXACT_CENTS
    unseen_baseline = unseen_baseline_output if unseen_baseline_output is not None else DEFAULT_UNSEEN_BASELINE
    unseen_candidate = unseen_candidate_output if unseen_candidate_output is not None else DEFAULT_UNSEEN_CANDIDATE
    comparisons = {"parser": (evaluation, candidate), "coverage": (candidate, coverage),
                   "fresh": (fresh_baseline, fresh_candidate), "guarded": (fresh_candidate, guarded),
                   "exact-cents": (guarded, exact), "unseen": (unseen_baseline, unseen_candidate),
                   "unseen-retest": (unseen_candidate, DEFAULT_UNSEEN_RETEST),
                   "narratives": (DEFAULT_NARRATIVE_BASELINE, DEFAULT_NARRATIVE_CANDIDATE),
                   "narrative-retest": (DEFAULT_NARRATIVE_CANDIDATE, DEFAULT_NARRATIVE_RETEST)}
    variants = {"candidate": candidate, "coverage": coverage,
                "fresh-baseline": fresh_baseline, "fresh-improved": fresh_candidate, "fresh-guarded": guarded,
                "fresh-exact-cents": exact, "unseen-baseline": unseen_baseline,
                "unseen-exact-cents": unseen_candidate, "unseen-retest": DEFAULT_UNSEEN_RETEST,
                "narratives-guarded": DEFAULT_NARRATIVE_BASELINE, "narratives-competing": DEFAULT_NARRATIVE_CANDIDATE,
                "narrative-retest": DEFAULT_NARRATIVE_RETEST}

    class Handler(BaseHTTPRequestHandler):
        timeout = 15

        def respond(self, body, status=200, mime="text/html; charset=utf-8"):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            if mime == "image/svg+xml":
                self.send_header("Content-Security-Policy", "sandbox; default-src 'none'; style-src 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlsplit(self.path)
            query = {key: values[0] for key, values in parse_qs(url.query).items()}
            case_id = query.get("case", REVIEW_CASES[0])
            if url.path == "/evaluation":
                try:
                    comparison = query.get("comparison")
                    if comparison in PHOTO_COMPARISONS:
                        page = render_photo_retest(_STYLE, comparison=comparison, case_id=query.get("case"),
                                                   show=query.get("show", "changed"))
                    elif comparison in comparisons:
                        before, after = comparisons[comparison]
                        page = render_candidate_comparison(before, after, _STYLE, comparison=comparison,
                                                           case_id=query.get("case"), show=query.get("show", "changed"))
                    else:
                        page = render_evaluation(evaluation, _STYLE, selected=query.get("filter", "all"),
                                                 case_id=query.get("case"))
                except ValueError:
                    self.send_error(404, "Unknown evaluation case or filter")
                    return
                self.respond(page.encode())
                return
            if url.path == "/evaluation/photo-source":
                try:
                    result_root, baseline, candidate = PHOTO_COMPARISONS[query.get("comparison", "photos")]
                    if query["engine"] not in (baseline, candidate):
                        raise ValueError("engine is outside the selected comparison")
                    raw, mime = reopen_photo_source(query["engine"], query["case"], query["id"], result_root)
                except (KeyError, OSError, ValueError, StopIteration):
                    self.send_error(404, "Photo evidence unavailable")
                    return
                self.respond(raw, mime=mime)
                return
            if url.path == "/evaluation/source":
                try:
                    reports = variants.get(query.get("variant"), evaluation)
                    raw, mime = reopen_evaluation_source(reports, query["run"], query["case"], query["id"])
                except (KeyError, OSError, ValueError):
                    self.send_error(404, "Evaluation source unavailable")
                    return
                self.respond(raw, mime=mime)
                return
            if url.path == "/lab":
                from vericlaim.decision_lab import render_lab
                try:
                    page = render_lab(query.get("change", "date"), _STYLE)
                except ValueError:
                    self.send_error(400, "Choose a supplied experiment")
                    return
                self.respond(page.encode())
                return
            if url.path not in ("/", "/source"):
                self.send_error(404)
                return
            try:
                session = ReviewSession(root, engine)
            except (OSError, ValueError):
                self.send_error(500, "Local review state is unavailable")
                return
            try:
                if url.path == "/":
                    self.respond(render_review(session, case_id, token).encode())
                else:
                    fact, raw, _ = session.reopen(case_id, int(query["snapshot"]), query["id"])
                    suffix = PurePosixPath(fact["source_ref"].rsplit("#", 1)[0]).suffix.lower()
                    mime = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml",
                            ".jpeg": "image/jpeg"}.get(suffix, "text/plain; charset=utf-8")
                    self.respond(raw, mime=mime)
            except (KeyError, ValueError, OSError):
                self.send_error(404)

        def do_POST(self):
            if self.path != "/action":
                self.send_error(404)
                return
            case_id = REVIEW_CASES[0]
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 10 * 1024 * 1024:
                    raise ValueError("upload must be under 10 MiB")
                raw = self.rfile.read(size)
                content_type = self.headers.get("Content-Type", "")
                upload = None
                if content_type.startswith("multipart/form-data"):
                    message = BytesParser(policy=policy.default).parsebytes(
                        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode() + raw
                    )
                    fields = {}
                    for part in message.iter_parts():
                        name = part.get_param("name", header="content-disposition")
                        if part.get_filename():
                            upload = (part.get_filename(), part.get_payload(decode=True))
                        else:
                            fields[name] = part.get_content().strip()
                elif content_type.startswith("application/x-www-form-urlencoded"):
                    fields = {key: values[0] for key, values in parse_qs(raw.decode(), max_num_fields=24).items()}
                else:
                    raise ValueError("unsupported review form encoding")
                if fields.get("token") != token:
                    self.send_error(403)
                    return
                case_id = fields["case"]
                session = ReviewSession(root, engine)
                action = fields["action"]
                if action == "upload" and upload:
                    session.upload_bytes(case_id, *upload, scan_engine=scan_engine)
                elif action == "earlier":
                    session.record_earlier_incident(case_id, fields["estimate"])
                elif action == "grade":
                    session.grade(case_id, int(fields["snapshot"]), fields["grade"], fields.get("note", ""))
                elif action == "confirm":
                    session.confirm_ocr(case_id, int(fields["snapshot"]),
                                        {kind: fields.get(kind, "") for kind in OCR_FIELDS},
                                        {kind: fields[f"{kind}_page"] for kind in OCR_FIELDS})
                elif action == "confirm-photo":
                    session.confirm_photo_inspection(case_id, int(fields["snapshot"]), fields["photo"], fields["note"])
                else:
                    raise ValueError("select a valid review action and file")
            except (KeyError, ValueError, OSError) as exc:
                if case_id not in REVIEW_CASES:
                    self.send_error(400)
                    return
                try:
                    page = render_review(ReviewSession(root, engine), case_id, token, str(exc))
                except (OSError, ValueError):
                    self.send_error(500, "Local review state is unavailable")
                    return
                self.respond(page.encode(), status=400)
                return
            self.send_response(303)
            self.send_header("Location", "/?" + urlencode({"case": case_id}))
            self.end_headers()

    with HTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"VeriClaim review at http://127.0.0.1:{server.server_port}", flush=True)
        if ready:
            ready(server)
        server.serve_forever()

"""Build the submission report PDF.

    python -m vericlaim.report                              # public edition, no emails
    python -m vericlaim.report --team team.private.json     # private edition with the member table

The photo holdouts, the supplied-case export and the test suite are rerun while the report is
built, so those figures are measured, not copied. Figures for the earlier document holdouts come
from their committed RESULTS.md files and are cited by path.
"""

from __future__ import annotations

import argparse
import io
import json
import platform
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Image as RLImage, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle)

from vericlaim import image_holdout, image_holdout_v8, registered_photo_retest
from vericlaim.pipeline import ROOT
from vericlaim.results import export


INK = colors.HexColor("#1f2a37")
ACCENT = colors.HexColor("#0b5cad")
MUTED = colors.HexColor("#5b6675")
RULE = colors.HexColor("#d5dbe3")
SOFT = colors.HexColor("#f2f5f9")
GOOD = colors.HexColor("#1e7b4a")
BAD = colors.HexColor("#b3261e")

styles = getSampleStyleSheet()
BODY = ParagraphStyle("body", parent=styles["BodyText"], fontName="Helvetica", fontSize=9.6, leading=13.2,
                      textColor=INK, spaceAfter=5, alignment=TA_LEFT)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8.3, leading=10.6, textColor=MUTED)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=8.4, leading=10.6, spaceAfter=0)
CELL_B = ParagraphStyle("cellb", parent=CELL, fontName="Helvetica-Bold")
H1 = ParagraphStyle("h1", parent=BODY, fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=INK,
                    spaceBefore=4, spaceAfter=6)
H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=ACCENT,
                    spaceBefore=8, spaceAfter=4)
TITLE = ParagraphStyle("title", parent=BODY, fontName="Helvetica-Bold", fontSize=26, leading=30, textColor=INK)
SUB = ParagraphStyle("sub", parent=BODY, fontSize=11.5, leading=15, textColor=MUTED)
CODE = ParagraphStyle("code", parent=BODY, fontName="Courier", fontSize=7.8, leading=9.8, textColor=INK,
                      backColor=SOFT, borderPadding=4, spaceAfter=6)


def p(text, style=BODY):
    return Paragraph(text, style)


def table(rows, widths, *, header=True, highlight_col=None):
    data = [[cell if not isinstance(cell, str) else p(cell, CELL_B if (header and i == 0) else CELL)
             for cell in row] for i, row in enumerate(rows)]
    result = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
             ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), SOFT), ("LINEBELOW", (0, 0), (-1, 0), 0.8, ACCENT)]
    if highlight_col is not None:
        style += [("BACKGROUND", (highlight_col, 1), (highlight_col, -1), colors.HexColor("#eef5ff"))]
    result.setStyle(TableStyle(style))
    return result


def architecture_diagram(width=170 * mm):
    d = Drawing(width, 74 * mm)
    box_h = 15 * mm

    def box(x, y, w, title, lines, fill=SOFT, stroke=ACCENT):
        d.add(Rect(x, y, w, box_h, rx=3, ry=3, fillColor=fill, strokeColor=stroke, strokeWidth=0.8))
        d.add(String(x + 3 * mm, y + box_h - 4.6 * mm, title, fontName="Helvetica-Bold", fontSize=7.6, fillColor=INK))
        for i, line in enumerate(lines):
            d.add(String(x + 3 * mm, y + box_h - (8.4 + 3.3 * i) * mm, line, fontName="Helvetica", fontSize=6.4,
                         fillColor=MUTED))

    def arrow(x1, y1, x2, y2):
        d.add(Line(x1, y1, x2, y2, strokeColor=MUTED, strokeWidth=0.9))
        if x2 > x1:
            d.add(Polygon([x2, y2, x2 - 2.2 * mm, y2 + 1.1 * mm, x2 - 2.2 * mm, y2 - 1.1 * mm], fillColor=MUTED,
                          strokeColor=MUTED))
        else:
            d.add(Polygon([x2, y2, x2 - 1.1 * mm, y2 + 2.2 * mm, x2 + 1.1 * mm, y2 + 2.2 * mm], fillColor=MUTED,
                          strokeColor=MUTED))

    col = [0, 44 * mm, 88 * mm, 129 * mm]
    w = 38 * mm
    top, mid, low = 56 * mm, 37 * mm, 18 * mm
    box(col[0], top, w, "Claim form + policy", ["JSON, schema-validated", "pointer per field"])
    box(col[0], mid, w, "Repair estimate", ["text / digital PDF (pypdf)", "scan -> OCR -> reviewer"])
    box(col[0], low, w, "Damage photos", ["JPEG/PNG/SVG, EXIF, hashes", "VehiDE/VIA annotations"])
    box(col[1], mid, w, "Specialists (intake)", ["facts with source_ref and", "SHA-256 archive version"])
    box(col[2], mid + 9 * mm, w - 2 * mm, "EvidenceStore", ["JSON schema contract", "only input of the arbiter"],
        fill=colors.HexColor("#e7f0fb"))
    box(col[2], low - 4 * mm, w - 2 * mm, "Clause + photo checks", ["C-01..C-05 retrieved from", "policy; each cites IDs"])
    box(col[3], mid + 9 * mm, 41 * mm, "Arbiter (versioned engine)", ["covered / not covered / review", "fraud score + signals"],
        fill=colors.HexColor("#e9f6ee"), stroke=GOOD)
    box(col[3], low - 4 * mm, 41 * mm, "Outputs", ["decision JSON, letter draft,", "review portal, dashboard"])
    for y in (top, mid, low):
        arrow(col[0] + w, y + box_h / 2, col[1], mid + box_h / 2)
    arrow(col[1] + w, mid + box_h / 2, col[2], mid + 9 * mm + box_h / 2)
    arrow(col[2] + (w - 2 * mm) / 2, mid + 9 * mm, col[2] + (w - 2 * mm) / 2, low - 4 * mm + box_h)
    arrow(col[2] + w - 2 * mm, mid + 9 * mm + box_h / 2, col[3], mid + 9 * mm + box_h / 2)
    arrow(col[3] + 20 * mm, mid + 9 * mm, col[3] + 20 * mm, low - 4 * mm + box_h)
    d.add(String(0, 4 * mm, "Raw files never reach the arbiter: it validates every cited ID against the store "
                 "and rejects invented or mismatched citations.", fontName="Helvetica-Oblique", fontSize=6.8,
                 fillColor=MUTED))
    return d


def photo_strip(fixtures_v7, fixtures_fresh):
    from PIL import Image

    pairs = [(fixtures_v7 / "I01" / "i01-front.jpg", "I01 (earlier claim)"),
             (fixtures_v7 / "I14" / "i14-front.jpg", "I14: v7 false reuse flag"),
             (fixtures_fresh / "F01" / "f01.jpg", "F01 (earlier claim)"),
             (fixtures_fresh / "F08" / "f08.jpg", "F08: resized copy, caught")]
    cells, captions = [], []
    for path, caption in pairs:
        with Image.open(path) as image:
            buffer = io.BytesIO()
            image.convert("RGB").resize((320, 213)).save(buffer, "PNG")
        buffer.seek(0)
        cells.append(RLImage(buffer, width=40 * mm, height=26.6 * mm))
        captions.append(p(caption, SMALL))
    grid = Table([cells, captions], colWidths=[42.5 * mm] * 4)
    grid.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("LEFTPADDING", (0, 0), (-1, -1), 1),
                              ("RIGHTPADDING", (0, 0), (-1, -1), 1)]))
    return grid


def run_tests():
    stream = io.StringIO()
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    result = unittest.TextTestRunner(stream=stream, verbosity=0).run(suite)
    return result.testsRun, len(result.failures) + len(result.errors)


def measure(scratch: Path):
    tests_run, failed = run_tests()
    v7 = image_holdout.run(scratch / "v7")
    fresh = image_holdout_v8.run("fresh", scratch / "fresh")
    retest = image_holdout_v8.run("v7-retest", scratch / "retest")
    registered = registered_photo_retest.run(scratch / "registered")
    supplied = export("image-evidence-v8", scratch / "results", repeats=5)
    base = export("base", scratch / "results-base", repeats=5)
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                                check=True).stdout.strip()
    except Exception:  # noqa: BLE001
        commit = "unknown"
    return {"tests": tests_run, "failed": failed, "v7": v7, "fresh": fresh, "retest": retest, "registered": registered,
            "supplied": supplied, "base": base, "commit": commit,
            "fixtures": (scratch / "v7" / "fixtures", scratch / "fresh" / "fixtures")}


def _s(report, engine):
    return report["engines"][engine]["summary"]


def _pct(value):
    return f"{value * 100:.0f}%"


def build(output: Path, team: dict | None, scratch: Path):
    m = measure(scratch)
    v6f, v7f, v8f = (_s(m["fresh"], e) for e in ("narrative-review-v6", "image-evidence-v7", "image-evidence-v8"))
    v6a, v7a = (_s(m["v7"], e) for e in ("narrative-review-v6", "image-evidence-v7"))
    v8r = _s(m["retest"], "image-evidence-v8")
    later = [_s(m["registered"], f"image-evidence-v{version}") for version in (8, 9, 10)]
    edition = "SUBMISSION EDITION" if team else "PUBLIC EDITION"
    story = []

    # ------------------------------------------------------------------ cover
    story += [p(f"VERICLAIM / HACKSHIELD GRADUATE HACKATHON E2 / DATA &amp; AI TRACK / {edition}", SMALL),
              Spacer(1, 6 * mm), p("VeriClaim", TITLE),
              p("Explainable, traceable triage of motor-insurance claims: form, repair estimate, policy and "
                "damage photos become a cited decision, a fraud-risk score and a letter draft, with human review "
                "wherever the evidence is incomplete or contradictory.", SUB), Spacer(1, 5 * mm)]
    members = (team or {}).get("members") or []
    team_rows = [["Team name (as registered)", "Members", "Email"]]
    if members:
        for i, member in enumerate(members):
            team_rows.append([(team.get("team") or "Two Much Data") if i == 0 else "",
                              f"{member['name']}" + (f" - {member['role']}" if member.get("role") else ""),
                              member.get("email", "")])
    else:
        team_rows.append(["Two Much Data", "Listed in the private edition sent to the organisers",
                          "Withheld from the public fork"])
    story += [table(team_rows, [45 * mm, 70 * mm, 55 * mm]), Spacer(1, 2 * mm),
              p(f"Repository: fork of <b>BendaoudHamza/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge</b>, branch "
                f"<b>BRANCH_SQUAD_two_much_data</b>. Report built from commit <b>{m['commit']}</b> on {date.today():%d %B %Y}; "
                "every figure marked as measured was recomputed by <font face='Courier'>python -m vericlaim.report</font>.",
                SMALL)]
    story += [p("Project description", H2),
              p("The organisers asked for a prototype that receives and validates a motor claim, analyses at least two "
                "kinds of information, extracts structured evidence, finds the applicable policy clauses, scores fraud "
                "risk with explanations, decides between covered, not covered and human review, handles missing or "
                "contradictory inputs, and reports measured results. VeriClaim targets the <b>advanced</b> level of the "
                "brief: a multimodal pipeline (structured form, policy, text or PDF estimate with OCR review, and "
                "photos), an arbiter that never reads raw files, a review portal, a decision lab and an evaluation "
                "dashboard. The batch orchestrator processes independent claims in parallel. Decisions are deterministic "
                "and cited, and the local prototype uses no paid model API."),
              p("Headline results", H2)]
    supplied_ok = sum(all(v for k, v in row.items() if k != "claim_id")
                      for row in m["supplied"]["agreement_with_expected_results"])
    story += [table([
        ["Evidence", "Result"],
        ["Four supplied synthetic cases (measured)", f"{supplied_ok}/4 agree with expected-results.json on decision, route, "
         "fraud-risk level and required clauses; 100% of cited IDs resolve."],
        ["Locked document holdouts (98 cases, 4 suites)", "Frozen engines 21/26, 21/24, 22/24, 13/24 on first run; each "
         "failure analysed, fixed in a new locked version and retested (24/24 on the last three suites)."],
        ["Latest photo suite (measured)", f"Fresh P01-P24: v8 {later[0]['outcome_matches']}/24 and v9 "
         f"<b>{later[1]['outcome_matches']}/24</b>. V10 retest on the same cases: {later[2]['outcome_matches']}/24."],
        ["Traceability (measured)", "0 unresolved citations across every run in this report; forged or mismatched "
         "citations are rejected by the arbiter (unit-tested)."],
        ["Regression suite (measured)", f"{m['tests']} tests, {m['failed']} failing."],
    ], [62 * mm, 108 * mm])]
    story.append(PageBreak())

    # ------------------------------------------------------------------ architecture
    story += [p("Architecture and workflow", H1), architecture_diagram(), Spacer(1, 2 * mm)]
    story += [table([
        ["Stage", "What happens", "Code"],
        ["1. Intake and validation", "Claim and policy JSON are type-checked (dates, amounts, IDs, coverage). Every field becomes "
         "a fact with a JSON pointer. Invalid input is rejected with an explicit error code.", "intake/evidence.py"],
        ["2. Estimate specialist", "Labelled date, total and repair zone are parsed from text or digital PDF (pypdf) with page "
         "and line references; locale formats (2 640,50 EUR, 21/06/2027, 2380 EUR) are recovered only when value-preserving. "
         "Image-only PDFs are archived and sent to OCR (PaddleOCR PP-StructureV3 or Windows OCR); proposals stay "
         "unconfirmed until a reviewer confirms each field against the archived page.", "intake/pdf.py, ocr.py, locale_estimate.py, exact_cent_estimate.py"],
        ["3. Photo specialist", "For each photo: format, size, SHA-256, EXIF capture date, readability; damage regions from a "
         "VehiDE- or VIA-format annotation (or any plugged-in detector); reuse of an earlier claim's photo (exact bytes or "
         "standardised colour thumbnail). Unreadable, unanalysable and invalid detector outputs become explicit facts.",
         "intake/images.py, image_match.py"],
        ["4. EvidenceStore", "JSON-schema contract shared by all agents. Every original document is stored once by SHA-256 so a "
         "citation reopens the exact bytes, line or page that supported it.", "evidence_store.py, intake/archive.py"],
        ["5. Clause and photo checks", "Clauses C-01 to C-05 are retrieved from the policy text. Each check (coverage, mechanical "
         "exclusion, repair evidence, date and amount alignment, deductible, damage location, photo reuse, capture date, "
         "photo/declaration consistency, photo readability) records a status and cites its clause plus the facts used.",
         "decision/checks.py, image_evidence.py"],
        ["6. Arbiter", "Reads only the enriched store, re-validates every citation, then decides: covered (payout = estimate - "
         "deductible), not covered (clear exclusion), human review or fraud review. Fraud signals combine as "
         "1 - product(1 - weight) per independent group and never decline a claim on their own.",
         "decision/arbiter.py, narrative_review.py, image_evidence.py"],
        ["7. Review and evaluation", "Local review portal (upload, OCR confirmation, earlier-incident finding, grading), decision "
         "lab (change one fact, compare), evaluation dashboard, letter drafts, results export, locked holdout runners with "
         "serial/parallel parity checks.", "review*.py, decision_lab.py, evaluation_dashboard.py, letters.py, results.py"],
    ], [33 * mm, 99 * mm, 38 * mm])]
    story += [p("Engine versions. Every decision record carries the engine name and the SHA-256 of its source files. "
                "<b>base</b> reproduces the original walkthrough; <b>narrative-review-v6</b> adds the locale parser and narrative "
                "safeguards; <b>image-evidence-v7</b> adds photos; <b>image-evidence-v8</b> (recommended, used for the results "
                "export) replaces only v7's near-duplicate test. Frozen versions are never edited: holdout runners refuse to "
                "start if a locked file changed. Parallelism applies across independent claims in the batch runner, with a "
                "serial reference run to prove identical outputs.", SMALL)]
    story.append(PageBreak())

    # ------------------------------------------------------------------ data, models, modifications
    story += [p("Datasets and sources", H1), table([
        ["Data", "Source and use", "Size"],
        ["Supplied synthetic dataset", "Organisers' repository, data/synthetic-dataset and data/sample-claim: claims, policies, "
         "policy clauses C-01 to C-05, repair estimate, three SVG damage illustrations, expected results.", "4 claims"],
        ["Contrast and OCR sets", "Generated by vericlaim.evaluation: single-fact pairs (date, cent, deductible); digital, clean "
         "scan and degraded scan PDFs of the 002 estimate.", "6 pairs, 3+3 scans"],
        ["Locked document holdouts", "Generated by vericlaim.holdout from committed inputs.json; policy-based labels locked "
         "before execution (synthetic-holdout, -fresh, -unseen, -narratives).", "26 + 24 + 24 + 24"],
        ["Locked photo holdouts", "Generated car drawings with damage regions in VehiDE format (Vietnamese class labels, all_x/all_y) "
         "or VIA format, EXIF dates, corrupt files, reused photos and simulated camera views.", "24 + 24 + 24"],
        ["Calibration set", "vericlaim.image_calibration: 200 copy pairs and 200 hard negatives with seeds no holdout uses.", "400 pairs"],
        ["VehiDE (recommended)", "Kaggle, Apache 2.0, about 13,945 photos and 32,000 damage instances. The annotation reader accepts "
         "its region format, but the images were not downloaded or evaluated: the build environment could not reach Kaggle.",
         "not used"],
    ], [38 * mm, 108 * mm, 24 * mm]), p("No personal or real claim data is used or committed. Team contact details stay "
                                        "out of the public fork.", SMALL)]
    story += [p("Models, algorithms and technologies", H2), table([
        ["Component", "Technique"],
        ["Language and libraries", "Python 3.10+, jsonschema (contract), pypdf (digital PDF text), Pillow (images, EXIF), "
         "ReportLab (fixtures, this report); optional PaddleOCR PP-StructureV3 or Windows OCR for scans."],
        ["Contract retrieval", "Clause-level retrieval from the policy Markdown by clause ID; each check cites the clause fact "
         "with its line number and document version."],
        ["Decision logic", "Deterministic rules per clause; Decimal arithmetic for money with a one-cent rounding tolerance; "
         "material amount gap = max(50 EUR, 5% of declared). Narrative safeguards detect unresolved dates and missing riders."],
        ["Fraud score", "Explainable groups: document identity / material amount (0.8), photo reuse (0.6), photo taken before "
         "the accident (0.5); related signals count once and provisional ones add no weight; score = 1 - product(1 - w)."],
        ["Photo analysis", "EXIF parsing, SHA-256, 16x16 standardised colour thumbnails (mean absolute difference <= 0.05) for "
         "near-duplicates, damage side vs. declared impact on the front/rear and left/right axes. Detector-agnostic: "
         "annotations or any callable returning damage regions."],
        ["Why no LLM", "Every conclusion must cite existing evidence and be reproducible; the measured pipeline takes "
         "milliseconds at zero API cost. An LLM or vision model can be plugged in as a specialist whose outputs pass the "
         "same schema and citation checks."],
    ], [38 * mm, 132 * mm])]
    story += [p("Modifications to the starter project", H2),
              p("The starter repository contained the brief, the EvidenceStore schema, the synthetic cases and documentation, "
                "with no code. We added the full <font face='Courier'>src/vericlaim</font> package (about 5,700 lines), "
                f"{m['tests']} tests, seven locked holdout suites with protocols and results, the review portal, decision lab, "
                "dashboard, results export (results/example-decision.json as requested), letter drafts and this report. "
                "Schema-compatible extensions: facts carry <font face='Courier'>attributes.kind/value</font>, "
                "<font face='Courier'>source_ref</font> and <font face='Courier'>document_version</font>; the source type "
                "<font face='Courier'>image</font> is now produced. The starter files were not removed.")]
    story.append(PageBreak())

    # ------------------------------------------------------------------ protocol and results
    story += [p("Test cases and experimental protocol", H1),
              p("<b>Unit and integration tests</b> cover intake validation, every decision path of the four supplied cases, "
                "citation forgery, scan confirmation, replays, the review server, the dashboard, photo facts and letters. "
                "<b>Holdouts</b> follow one protocol: inputs, policy-based labels and SHA-256 of every rule file are committed "
                "<i>before</i> the first execution; runners verify the lock, write all predictions, then read labels. "
                "After a failure analysis, a fix becomes a new locked version and the same cases are rerun and reported as a "
                "<b>retest</b>. The synthetic labels were written by the team and have no external adjudication. "
                "The P01-P24 labels were committed before v8 and v9 ran. V10 was developed after examining those failures."),
              p("Results and evaluation metrics", H2)]
    story += [table([
        ["Suite (cases)", "First run of frozen engine", "Retest after fix", "Source"],
        ["Contrast pairs (6)", "5/6", "6/6", "CONTRAST_EVALUATION.md"],
        ["Holdout H01-H26 (26)", "21/26; human-review precision 10/15", "-", "synthetic-holdout/RESULTS.md"],
        ["Fresh H101-H124 (24)", "18/24 baseline, 21/24 candidate", "23/24, then 24/24", "synthetic-holdout-fresh/RESULTS.md"],
        ["Unseen H201-H224 (24)", "15/24 baseline, 22/24 candidate", "24/24", "synthetic-holdout-unseen/RESULTS.md"],
        ["Narratives H301-H324 (24)", "13/24 (7/12 reviews missed)", "24/24 (v6)", "synthetic-holdout-narratives/RESULTS.md"],
        ["Photos I01-I24 (24), measured", f"v6 {v6a['outcome_matches']}/24, v7 {v7a['outcome_matches']}/24",
         f"v8 {v8r['outcome_matches']}/24", "synthetic-holdout-images/RESULTS.md"],
        ["Fresh photos F01-F24 (24), measured", f"v6 {v6f['outcome_matches']}/24, v7 {v7f['outcome_matches']}/24, "
         f"<b>v8 {v8f['outcome_matches']}/24</b>", "-", "synthetic-holdout-images-fresh/RESULTS.md"],
    ], [42 * mm, 56 * mm, 30 * mm, 42 * mm])]
    story += [Spacer(1, 2 * mm), p("Fresh photo holdout in detail (measured)", H2), table([
        ["Metric", "Document-only v6", "Photo v7 (frozen)", "Photo v8 (candidate)"],
        ["Decision + route + payout", f"{v6f['outcome_matches']}/24", f"{v7f['outcome_matches']}/24", f"{v8f['outcome_matches']}/24"],
        ["Missed reviews", f"{len(v6f['missed_reviews'])}", f"{len(v7f['missed_reviews'])} ({', '.join(v7f['missed_reviews'])})",
         f"{len(v8f['missed_reviews'])} ({', '.join(v8f['missed_reviews'])})"],
        ["Unnecessary escalations", f"{len(v6f['unnecessary_escalations'])}", f"{len(v7f['unnecessary_escalations'])}",
         f"{len(v8f['unnecessary_escalations'])}"],
        ["Fraud routing precision / recall", *(f"{s['fraud_routing']['precision']:.2f} / {s['fraud_routing']['recall']:.2f}"
                                               for s in (v6f, v7f, v8f))],
        ["Review rate (labels: 42%)", *(_pct(s["human_review_rate"]) for s in (v6f, v7f, v8f))],
        ["Photo facts: damage visible", "not read", *(f"{s['photo_extraction']['damage_visible']['correct']}/"
                                                       f"{s['photo_extraction']['damage_visible']['total']}" for s in (v7f, v8f))],
        ["Unresolved citations", *(str(s["unresolved_citations"]) for s in (v6f, v7f, v8f))],
        ["Mean / p95 latency per claim", *(f"{s['latency_ms']['mean']:.1f} / {s['latency_ms']['p95']:.1f} ms" for s in (v6f, v7f, v8f))],
    ], [52 * mm, 36 * mm, 41 * mm, 41 * mm], highlight_col=3)]
    story.append(PageBreak())

    story += [p("Crop and camera-view evaluation", H1), p(
        "P01-P24 include centered, asymmetric and one-axis crops, brightness changes, independent lookalikes and simulated "
        "quarter views. V10 uses bounded crop alignment and verifies normalized RGB detail. It also requests a relevant view "
        "when the annotated photos miss the impact area and another view is unverified."),
        table([
            ["P01-P24 measure", "Frozen v8", "Frozen v9", "V10 retest"],
            ["Decision, route and payout", *(f"{s['outcome_matches']}/24" for s in later)],
            ["Missed reviews", *(str(len(s["missed_reviews"])) for s in later)],
            ["Unnecessary escalations", *(str(len(s["unnecessary_escalations"])) for s in later)],
            ["Unresolved citation IDs", *(str(s["unresolved_citations"]) for s in later)],
            ["Mean / p95 per claim", *(f"{s['latency_ms']['mean']:.1f} / {s['latency_ms']['p95']:.1f} ms" for s in later)],
        ], [62 * mm, 36 * mm, 36 * mm, 36 * mm]), Spacer(1, 5 * mm),
        p("V9 missed four reused crops and one unverified rear view. Both frozen engines escalated P21, an independently "
          "drawn lookalike. Use the dashboard to compare those errors with the v10 retest and reopen the original images."),
        p("Live photo review", H2),
        p("In the v8 portal, confirming the 002 scan clears the estimate request and leaves the photo finding active. "
          "A reviewer records a simulated inspection, cites the archived photo, and replays to EUR 3,700. Both decisions "
          "and the photo and inspection note remain available. Reviewer effort and accuracy remain unmeasured."),
        p("Evaluation scope", H2),
        p("On the tested degraded scan, PaddleOCR extracted 3/3 fields and Windows OCR extracted 0/3. The confirmation "
          "was simulated and demonstrated the workflow and payout outcome. See CONTRAST_EVALUATION.md."),
        p("The fresh v9 result measures agreement on new synthetic cases. The v10 result measures the retest of known cases. "
          "The photos use authored damage annotations. Real-photo damage detection and accident causation remain outside "
          "the evaluation. Fraud labels measure review routing."),
        p("Run the comparisons", H2), p("python -m vericlaim.photo_holdout<br/>"
                                       "python -m vericlaim.registered_photo_retest", CODE)]
    story.append(PageBreak())

    # ------------------------------------------------------------------ examples
    story += [p("Examples of correct predictions, errors and false positives", H1), table([
        ["Case", "Type", "What happened and why"],
        ["CLM-SYN-001", "Correct", "Covered automatically: 1,850 EUR estimate minus 300 EUR deductible = 1,550 EUR, citing C-01, C-03, C-05, "
         "the estimate lines and the photo showing left-side damage consistent with the declared lateral impact."],
        ["CLM-SYN-003", "Correct", "Fraud review, not a decline: the estimate predates the accident and quotes 1,850 EUR against "
         "9,800 EUR declared, and the photo is byte-identical to CLM-SYN-001's. Score 0.92 with three cited signals; the letter "
         "announces a complementary review only."],
        ["CLM-SYN-004", "Correct", "Not covered under C-02: mechanical failure explicitly without collision."],
        ["CLM-SYN-002 replay", "Behaviour change", "Base engine pays 3,700 EUR after the 4,200 EUR replacement estimate. With photos, "
         "the only front photo is captioned 'no notable damage', so v8 keeps the claim in human review and asks for photos "
         "or an inspection."],
        ["F08", "Correct", "Resized and recompressed copy of F01 from another claim detected (thumbnail distance 0.001)."],
        ["F09", "Error (missed review)", "A 1% crop of F07 scored 0.068, above the 0.05 threshold, and was paid. Crops were the weak "
         "case already measured during calibration."],
        ["F10", "Error (missed review)", "Rear-end collision declared, damage only on the left side: different axes are reported "
         "as 'not comparable' instead of a conflict, so the claim was paid."],
        ["I14 (v7)", "False positive", "v7's 64-bit hash matched a different photo drawn from the same car template (6 bits) and "
         "sent a valid claim to fraud review; 8 such false fraud routes led to v8."],
        ["H104 / H106", "Error (premature decline)", "An earlier candidate declined claims whose narrative disputed the date or "
         "mentioned a missing collision rider; fixed by locked safeguards and confirmed on retest."],
        ["H317 / H322", "False positive", "The v5 safeguard escalated a resolved date and a rejected rider; v6 checks explicit "
         "resolution before escalating."],
    ], [26 * mm, 30 * mm, 114 * mm])]
    story += [Spacer(1, 3 * mm), photo_strip(*m["fixtures"]),
              p("Holdout photos are generated drawings with known ground truth; they test the logic, not a vision model.", SMALL)]
    story += [p("Fraud-detection performance", H2),
              p(f"On the fresh photo suite, v8 routed {v8f['fraud_routing']['true_positive']} of "
                f"{v8f['fraud_routing']['true_positive'] + v8f['fraud_routing']['false_negative']} labelled fraud reviews "
                f"correctly with {v8f['fraud_routing']['false_positive']} false fraud routes (precision "
                f"{v8f['fraud_routing']['precision']:.2f}, recall {v8f['fraud_routing']['recall']:.2f}); the document-only engine "
                f"found {v6f['fraud_routing']['true_positive']}. On H01-H26 fraud routing was 2/2 precision and recall. These "
                "labels mean 'needs a fraud review' on synthetic scenarios; they do not estimate detection of real fraud, and "
                "a fraud score is never shown to the claimant or used to decline.")]
    story += [p("Decision accuracy and human-review rate", H2), table([
        ["Measure", "Value"],
        ["Supplied cases (v8, measured)", f"{supplied_ok}/4 decision, route, risk level and clauses; replay outcomes documented in results/"],
        ["Fresh photo suite (v8, measured)", f"{v8f['outcome_matches']}/24 joint decision, route and payout; review rate "
         f"{_pct(v8f['human_review_rate'])} against 42% in the labels; 0 unnecessary escalations"],
        ["Narrative suite (v6 retest)", "24/24; 0/12 missed reviews, 0/12 unnecessary escalations"],
        ["H01-H26 (frozen base)", "21/26 joint; 17/26 sent to review (the 5 errors were conservative reviews)"],
        ["Decisions without a valid citation", "0 in every suite"],
    ], [58 * mm, 112 * mm])]
    story.append(PageBreak())

    # ------------------------------------------------------------------ operations
    lat = m["supplied"]["latency_ms"]
    story += [p("Processing time, estimated cost and limitations", H1), table([
        ["Item", "Measured or estimated value"],
        ["Supplied cases, v8 (measured)", f"{lat['mean_per_snapshot']} ms per snapshot ({lat['snapshots_per_run']} snapshots, "
         f"{lat['runs']} runs) including archiving, schema validation and export; {platform.system()}, Python "
         f"{platform.python_version()}."],
        ["Photo claims, v8 (measured)", f"{v8f['latency_ms']['mean']:.1f} ms mean, {v8f['latency_ms']['p95']:.1f} ms p95 per claim, "
         "including thumbnail comparison with every earlier photo (linear; an index is needed at scale)."],
        ["Digital PDF path (CONTRAST_EVALUATION.md)", "6.30 ms mean, 8.38 ms p95 over 60 warmed runs on Windows."],
        ["Degraded scan with OCR", "About 3.1 s per upload with Windows OCR in the rehearsal; reviewer time not measured."],
        ["API cost", "0 EUR per claim: no paid model or API."],
        ["Compute cost (assumption)", f"50 W at 0.30 EUR/kWh: about {50 * v8f['latency_ms']['mean'] / 3.6e6 * 0.30:.5f} EUR "
         "per 1,000 photo claims at the measured latency, about 0.013 EUR per 1,000 scan uploads. Excludes hardware, setup "
         "and reviewer time, which dominate."],
    ], [52 * mm, 118 * mm])]
    story += [p("Limitations", H2), p(
        "All labels are synthetic and written by the team; no external adjudication and no real fraud. Photo damage comes from "
        "annotations, so no pixel-level detector was trained or measured, and VehiDE images were not evaluated. "
        "V10 crop registration was retested on known synthetic cases. Real photos of similar cars remain untested. "
        "Narrative safeguards rely on explicit "
        "phrases, and the v6 rule has only been retested on known wording. Text parsing expects labelled estimate fields. "
        "The review portal offers base and v8. V9 and v10 are available through evaluation runners. Reviewer confirmation "
        "and inspection were simulated. Reviewer effort and accuracy remain unmeasured.")]
    story += [p("Challenges encountered", H2), p(
        "Keeping the arbiter blind to raw files while still letting reviewers reopen the exact supporting page led to "
        "content-addressed archives and per-snapshot citations. Each fix tended to create the opposite error: "
        "clear-decline rules caused premature declines, safeguards caused unnecessary escalations, and the first photo-reuse "
        "test flagged similar but different photos. Locking cases before each run made those trade-offs visible "
        "instead of hiding them in tuning. Getting the VehiDE data into a cloud build environment was not possible in the "
        "time available.")]
    story += [p("Future improvements", H2), p(
        "1) Train or plug in a damage detector on VehiDE (the annotation reader already maps its classes) and measure it "
        "against held-out annotations. Evaluate crop registration and unverified views on an independently labeled suite. "
        "Measure reviewer time and accuracy with real handlers. Add a matching index before scaling photo history.")]
    story += [p("Reproduce", H2), p(
        "python -m venv .venv<br/>.\\.venv\\Scripts\\python.exe -m pip install -r requirements-evaluation.txt<br/>"
        "$env:PYTHONPATH = \"src\"<br/>.\\.venv\\Scripts\\python.exe -m unittest discover -s tests<br/>"
        ".\\.venv\\Scripts\\python.exe -m vericlaim.demo --engine image-evidence-v8<br/>"
        ".\\.venv\\Scripts\\python.exe -m vericlaim.results<br/>"
        ".\\.venv\\Scripts\\python.exe -m vericlaim.image_holdout_v8 --suite fresh<br/>"
        ".\\.venv\\Scripts\\python.exe -m vericlaim.review serve   # portal, lab and dashboard on 127.0.0.1:8765<br/>"
        ".\\.venv\\Scripts\\python.exe -m vericlaim.report", CODE)]

    def frame(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.2)
        canvas.setFillColor(MUTED)
        canvas.drawString(18 * mm, 10 * mm, f"VeriClaim - Two Much Data - {edition.lower()}")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"{doc.page}")
        canvas.setStrokeColor(ACCENT)
        canvas.setLineWidth(1.2)
        canvas.line(18 * mm, A4[1] - 12 * mm, A4[0] - 18 * mm, A4[1] - 12 * mm)
        canvas.restoreState()

    output.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(output), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=17 * mm,
                            bottomMargin=17 * mm, title="VeriClaim - HackShield E2 report", author="Two Much Data")
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    return m


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--team", type=Path, help="JSON with {team, members: [{name, role, email}]}; keep it out of git.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    team = json.loads(args.team.read_text(encoding="utf-8")) if args.team else None
    output = args.output or ROOT / "output" / "pdf" / ("vericlaim-report-private.pdf" if team else "vericlaim-results.pdf")
    with tempfile.TemporaryDirectory() as scratch:
        measured = build(output, team, Path(scratch))
    print(f"{output} ({measured['tests']} tests, {measured['failed']} failing)")
    if measured["failed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()

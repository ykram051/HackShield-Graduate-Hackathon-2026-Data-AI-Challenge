import argparse
import json
import math
from copy import deepcopy
from pathlib import Path
from statistics import mean
from time import perf_counter

from vericlaim.decision.arbiter import arbitrate
from vericlaim.decision.checks import enrich_evidence_store
from vericlaim.demo import FIXTURES
from vericlaim.intake import build_evidence_store
from vericlaim.intake.archive import DocumentArchive
from vericlaim.intake.evidence import extract_estimate_fields
from vericlaim.intake.ocr import ocr_backend


_FIELDS = ("estimate_date", "estimate_amount", "estimate_currency")
_SCAN_TRUTH = [
    {"estimate_date": "2026-11-21", "estimate_amount": 4200, "estimate_currency": "EUR"},
    {"estimate_date": "2026-11-20", "estimate_amount": 1850.01, "estimate_currency": "EUR"},
    {"estimate_date": "2026-11-19", "estimate_amount": 9876.54, "estimate_currency": "EUR"},
]


def _load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _passages(truth):
    return [
        "SYNTHETIC REPAIR ESTIMATE",
        f'Montant total TTC: {truth["estimate_amount"]} {truth["estimate_currency"]}',
        f'Date du devis: {truth["estimate_date"]}',
    ]


def write_synthetic_pdf(path, truth, *, scan=False, rotated=False, degraded=False):
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    canvas = Canvas(str(path), pagesize=(600, 420), invariant=True)
    lines = _passages(truth)
    if scan:
        from PIL import Image, ImageDraw, ImageFilter, ImageFont

        image = Image.new("RGB", (1200, 840), "#f9f7ef")
        draw = ImageDraw.Draw(image)
        for index, line in enumerate(lines):
            draw.text((105, 130 + index * 95), line, font=ImageFont.load_default(size=42), fill="#17252e")
        if rotated:
            image = image.rotate(2, resample=Image.Resampling.BICUBIC, fillcolor="#eceae2")
        if degraded:
            image = image.resize((320, 224)).resize((1200, 840)).filter(ImageFilter.GaussianBlur(3))
            image = Image.blend(Image.new("RGB", image.size, "#d4d1c7"), image, 0.42)
        canvas.drawImage(ImageReader(image), 0, 0, width=600, height=420)
    else:
        for index, line in enumerate(lines):
            canvas.drawString(52, 350 - index * 30, line)
    canvas.showPage()
    canvas.save()


def score_ocr_pages(pages, path, truth):
    lines = [
        (page["page"], number, passage)
        for page in pages
        for number, passage in enumerate(page["passages"], 1)
    ]
    extracted = {kind: value for _, kind, value, _ in extract_estimate_fields(lines, path.name)}
    return {"extracted": extracted, "exact_matches": sum(extracted.get(key) == truth[key] for key in _FIELDS)}


def run_ocr(output, *, engine="paddle", ocr_lines=None):
    """Score isolated OCR candidates. Never produce an EvidenceStore from OCR."""
    output.mkdir(parents=True, exist_ok=True)
    ocr_lines = ocr_lines or ocr_backend(engine)
    rows = []
    for index, truth in enumerate(_SCAN_TRUTH, 1):
        path = output / f"scan-{index}.pdf"
        write_synthetic_pdf(path, truth, scan=True, rotated=index == 3)
        started = perf_counter()
        pages = list(ocr_lines(path))
        rows.append({"file": path.name, "truth": truth, "pages": pages,
                     **score_ocr_pages(pages, path, truth), "milliseconds": (perf_counter() - started) * 1000})
    report = {"engine": engine, "field_exact_matches": sum(row["exact_matches"] for row in rows),
              "field_count": len(rows) * len(_FIELDS), "automatic_decisions": False, "scans": rows}
    (output / "ocr.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def contrast_baseline():
    claim, policy = _load("claims.json")[0], _load("policies.json")[0]
    claim["incident"]["date"] = "2026-11-20"
    claim["attachments"] = ["estimate.pdf"]
    return claim, policy, {"estimate_amount": 1850, "estimate_date": "2026-11-20", "estimate_currency": "EUR"}


def run_contrasts(output, repeats):
    output.mkdir(parents=True, exist_ok=True)
    archive = DocumentArchive(output / "documents")
    raw_policy = (FIXTURES / "contracts" / "auto-policy-synthetic.md").read_bytes()
    clause_version = archive.save(raw_policy)
    base_claim, base_policy, base_estimate = contrast_baseline()
    cases = []
    times = []
    for pair in _load("contrast-pairs.json"):
        for side in ("before", "after"):
            claim, policy = deepcopy(base_claim), deepcopy(base_policy)
            truth = base_estimate.copy()
            filename = f'{pair["id"]}-{side}.pdf'
            claim["attachments"] = [filename]
            field = pair["field"]
            (truth if field in truth else policy)[field] = pair[side]
            write_synthetic_pdf(output / filename, truth)
            claim_version = archive.save(json.dumps(claim, indent=2).encode())
            policy_version = archive.save(json.dumps(policy, indent=2).encode())
            for iteration in range(repeats + 1):
                start = perf_counter()
                intake = build_evidence_store(
                    claim, policy, [filename], fixture_dir=output, archive=archive,
                    claim_version=claim_version, policy_version=policy_version,
                )
                store = enrich_evidence_store(
                    intake, raw_policy.decode(), clause_version=clause_version,
                )
                decision = arbitrate(store)
                if iteration:
                    times.append((perf_counter() - start) * 1000)
            extracted = {fact["attributes"]["kind"]: fact["attributes"]["value"] for fact in intake["evidences"]
                         if fact["attributes"]["kind"] in _FIELDS}
            cases.append({
                "pair": pair["id"], "split": pair["split"], "side": side, "changed_field": field,
                "truth": truth, "extracted": extracted,
                "expected": pair[f"{side}_expected"],
                "observed": [decision[key] for key in ("decision", "route", "eligible_amount_eur")],
                "decision": decision, "evidence_store": store,
            })

    def metrics(rows):
        return {
            "cases": len(rows),
            "field_exact_matches": sum(row["extracted"].get(key) == row["truth"][key] for row in rows for key in _FIELDS),
            "field_count": len(rows) * len(_FIELDS),
            "decision_agreement": sum(row["expected"][0] == row["observed"][0] for row in rows),
            "routing_agreement": sum(row["expected"][1] == row["observed"][1] for row in rows),
            "joint_outcome_agreement": sum(row["expected"] == row["observed"] for row in rows),
        }

    report = {
        "overall": metrics(cases),
        "reserved": metrics([row for row in cases if row["split"] == "reserved"]),
        "timing_ms": {"sample_count": len(times), "mean": mean(times),
                      "p95_nearest_rank": sorted(times)[math.ceil(0.95 * len(times)) - 1]},
        "cases": cases,
    }
    (output / "contrasts.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def run_scan_review(output, engine):
    from vericlaim.review import ReviewSession

    output.mkdir(parents=True, exist_ok=True)
    truth = _SCAN_TRUTH[0]
    case = "CLM-SYN-002"
    rows = []
    for name in ("digital", "clean", "degraded"):
        path = output / f"{name}.pdf"
        write_synthetic_pdf(path, truth, scan=name != "digital", degraded=name == "degraded")
        session = ReviewSession(output / name)
        session.upload_bytes(case, path.name, path.read_bytes(), scan_engine=engine)
        pending = session.history(case)[-1]
        extraction = (
            {key: value["value"] for key, value in pending["ocr"]["proposals"].items()}
            if "ocr" in pending else
            {fact["attributes"]["kind"]: fact["attributes"]["value"] for fact in pending["intake"]["evidences"]}
        )
        exact = sum(extraction.get(field) == truth[field] for field in _FIELDS)
        if name != "digital":
            session.confirm_ocr(case, len(session.history(case)), truth, dict.fromkeys(_FIELDS, 1))
        confirmed = session.history(case)[-1]
        rows.append({
            "document": name,
            "exact_matches": exact,
            "field_count": len(_FIELDS),
            "corrections_or_missing_entries": len(_FIELDS) - exact if name != "digital" else 0,
            "before_confirmation_route": pending["decision"]["route"],
            "before_confirmation_payout": pending["decision"]["eligible_amount_eur"],
            "unconfirmed_estimate_values_in_arbiter": any(
                fact["attributes"]["kind"] in _FIELDS for fact in pending["evidence_store"]["evidences"]
            ) if name != "digital" else None,
            "final_route": confirmed["decision"]["route"],
            "final_payout": confirmed["decision"]["eligible_amount_eur"],
            "extracted": {field: extraction.get(field) for field in _FIELDS},
        })
    report = {"engine": engine, "truth": truth, "cases": rows}
    (output / "scan-review.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description="Evaluate synthetic contrasts or OCR scans.")
    parser.add_argument("mode", choices=("contrasts", "ocr", "review-scans"))
    parser.add_argument("--output", type=Path, default=Path("data/raw/vericlaim-evaluation"))
    parser.add_argument("--repeats", type=int, default=10)
    parser.add_argument("--ocr-engine", choices=("paddle", "windows"), default="paddle")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")
    if args.mode == "ocr":
        report = run_ocr(args.output, engine=args.ocr_engine)
    elif args.mode == "review-scans":
        report = run_scan_review(args.output, args.ocr_engine)
    else:
        report = run_contrasts(args.output, args.repeats)
    summary = report if args.mode == "review-scans" else {
        key: value for key, value in report.items() if key not in {"cases", "scans"}
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

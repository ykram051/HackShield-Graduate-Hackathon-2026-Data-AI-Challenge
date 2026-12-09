import argparse
import json
import math
from copy import deepcopy
from pathlib import Path
from statistics import mean
from subprocess import run
from tempfile import TemporaryDirectory
from time import perf_counter

from vericlaim.decision.arbiter import arbitrate
from vericlaim.decision.checks import enrich_evidence_store
from vericlaim.demo import FIXTURES
from vericlaim.intake import build_evidence_store
from vericlaim.intake.archive import DocumentArchive
from vericlaim.intake.evidence import extract_estimate_fields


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


def write_synthetic_pdf(path, truth, *, scan=False, rotated=False):
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    canvas = Canvas(str(path), pagesize=(600, 420), invariant=True)
    lines = _passages(truth)
    if scan:
        from PIL import Image, ImageDraw, ImageFont

        image = Image.new("RGB", (1200, 840), "#f9f7ef")
        draw = ImageDraw.Draw(image)
        for index, line in enumerate(lines):
            draw.text((105, 130 + index * 95), line, font=ImageFont.load_default(size=42), fill="#17252e")
        if rotated:
            image = image.rotate(2, resample=Image.Resampling.BICUBIC, fillcolor="#eceae2")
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
    if ocr_lines is None:
        from paddleocr import PPStructureV3
        pipeline = PPStructureV3(
            device="cpu", enable_mkldnn=False, cpu_threads=2,
            use_doc_orientation_classify=False, use_doc_unwarping=False,
            use_textline_orientation=False, use_table_recognition=False, use_formula_recognition=False,
            use_chart_recognition=False, use_seal_recognition=False,
            text_detection_model_name="PP-OCRv5_mobile_det",
            text_recognition_model_name="en_PP-OCRv5_mobile_rec",
            layout_detection_model_name="PP-DocLayout-S",
        )

        def ocr_lines(path):
            for index, result in enumerate(pipeline.predict(str(path)), 1):
                payload = result.json["res"]
                yield {
                    "page": index if payload.get("page_index") is None else payload["page_index"] + 1,
                    "passages": list(payload["overall_ocr_res"]["rec_texts"]),
                    "layout_labels": [box["label"] for box in payload["layout_det_res"]["boxes"]],
                }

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


def windows_ocr(path):
    script = Path(__file__).resolve().parents[2] / "scripts" / "read-windows-ocr.ps1"
    with TemporaryDirectory() as directory:
        prefix = Path(directory) / "page"
        run(["pdftoppm", "-r", "150", "-png", str(path), str(prefix)], check=True)
        pages = sorted(Path(directory).glob("page-*.png"),
                       key=lambda item: int(item.stem.rsplit("-", 1)[-1]))
        for index, image in enumerate(pages, 1):
            result = run(
                ["powershell.exe", "-NoProfile", "-File", str(script), "-Image", str(image)],
                check=True, capture_output=True, text=True,
            )
            yield {"page": index, "passages": json.loads(result.stdout)}


def run_contrasts(output, repeats):
    output.mkdir(parents=True, exist_ok=True)
    archive = DocumentArchive(output / "documents")
    raw_policy = (FIXTURES / "contracts" / "auto-policy-synthetic.md").read_bytes()
    clause_version = archive.save(raw_policy)
    base_claim, base_policy = _load("claims.json")[0], _load("policies.json")[0]
    base_claim["incident"]["date"] = "2026-11-20"
    cases = []
    times = []
    for pair in _load("contrast-pairs.json"):
        for side in ("before", "after"):
            claim, policy = deepcopy(base_claim), deepcopy(base_policy)
            truth = {"estimate_amount": 1850, "estimate_date": "2026-11-20", "estimate_currency": "EUR"}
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


def main():
    parser = argparse.ArgumentParser(description="Evaluate synthetic contrasts or OCR scans.")
    parser.add_argument("mode", choices=("contrasts", "ocr"))
    parser.add_argument("--output", type=Path, default=Path("data/raw/vericlaim-evaluation"))
    parser.add_argument("--repeats", type=int, default=10)
    parser.add_argument("--ocr-engine", choices=("paddle", "windows"), default="paddle")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")
    if args.mode == "ocr":
        report = run_ocr(args.output, engine=args.ocr_engine,
                         ocr_lines=windows_ocr if args.ocr_engine == "windows" else None)
    else:
        report = run_contrasts(args.output, args.repeats)
    print(json.dumps({key: value for key, value in report.items() if key not in {"cases", "scans"}}, indent=2))


if __name__ == "__main__":
    main()

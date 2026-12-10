"""Fresh locked photo holdout for image-evidence-v8, plus a retest on the images-v7 suite.

    python -m vericlaim.image_holdout_v8 [--suite fresh|v7-retest]

``fresh`` runs narrative-review-v6, the frozen image-evidence-v7 and the image-evidence-v8 candidate
on ``data/synthetic-holdout-images-fresh``. ``v7-retest`` reruns v8 on the 24 images-v7 cases; those
cases informed the v8 change, so that run is a retest, not a holdout.
"""

from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
from time import perf_counter

from vericlaim.engines import assess, engine_version, intake, new_history
from vericlaim.image_holdout import (POLICY, SUITE as V7_SUITE, _annotation, _digest, _draw_car, _save_image,
                                     score)
from vericlaim.intake.archive import DocumentArchive
from vericlaim.pipeline import ROOT


FRESH = ROOT / "data" / "synthetic-holdout-images-fresh"
SUITES = {"fresh": (FRESH, ("narrative-review-v6", "image-evidence-v7", "image-evidence-v8")),
          "v7-retest": (V7_SUITE, ("image-evidence-v7", "image-evidence-v8"))}


def verify(suite_dir):
    lock = json.loads((suite_dir / "lock.json").read_text(encoding="utf-8"))
    for name, key in (("inputs.json", "input_sha256"), ("labels.json", "label_sha256")):
        if _digest(suite_dir / name) != lock[key]:
            raise ValueError(f"{name} differs from the locked version")
    rules = dict(lock["rules"])
    if suite_dir == V7_SUITE:  # the retest also pins the v8 files from the fresh lock
        rules.update(json.loads((FRESH / "lock.json").read_text(encoding="utf-8"))["rules"])
    for relative, expected in rules.items():
        if _digest(ROOT / relative) != expected:
            raise ValueError(f"{relative} differs from the locked rule version")
    return lock


def _transform(raw, transform):
    from PIL import Image, ImageEnhance

    with Image.open(io.BytesIO(raw)) as original:
        image = original.convert("RGB")
    kind, _, amount = transform.partition(":")
    value = float(amount) if amount else None
    if kind == "resize-recompress":
        image = image.resize((int(image.width * (value or 0.7)), int(image.height * (value or 0.7))))
    elif kind == "brightness":
        image = ImageEnhance.Brightness(image).enhance(value)
    elif kind == "crop":
        dx, dy = int(image.width * value), int(image.height * value)
        image = image.crop((dx, dy, image.width - dx, image.height - dy))
    else:
        raise ValueError(f"unknown transform {transform}")
    return _save_image(image, "jpeg", None)


def build_fixtures(cases, root):
    generated = {}
    for case in cases:
        folder = root / case["id"]
        folder.mkdir(parents=True, exist_ok=True)
        estimate = case["estimate"]
        lines = [f"Devis synthetique {case['id']}", f"Montant total TTC: {estimate['amount']} EUR",
                 f"Date du devis: {estimate['date']}"] + ([f"Zone: {estimate['zone']}"] if estimate.get("zone") else [])
        (folder / "estimate.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        references = ["estimate.txt"]
        for index, photo in enumerate(case["photos"]):
            if "copy_of" in photo:
                raw, sidecar = generated[tuple(photo["copy_of"].split("/"))]
                if photo.get("transform"):
                    raw = _transform(raw, photo["transform"])
            else:
                image, boxes = _draw_car(photo["view"], photo["damages"], car=photo.get("car", "#b8b8b8"),
                                         background=photo.get("background", "#cfe0e8"), seed=f"{case['id']}-{index}")
                raw = _save_image(image, photo["format"], photo.get("exif_date"))
                sidecar = _annotation(photo, boxes, photo["annotation"]) if photo["annotation"] in ("vehide", "via") else None
                generated[(case["id"], photo["name"])] = (raw, sidecar)
            if photo.get("corrupt"):
                raw = raw[: len(raw) // 3]
            (folder / photo["name"]).write_bytes(raw)
            if sidecar is not None:
                entry = next(iter(sidecar.values()))
                key = "name" if "name" in entry else "filename"
                (folder / (photo["name"] + ".annotations.json")).write_text(
                    json.dumps({photo["name"]: {**entry, key: photo["name"]}}, indent=2), encoding="utf-8")
            references.append(photo["name"])
        case["_references"], case["_folder"] = references, folder


def run_engine(cases, engine, output):
    archive = DocumentArchive(output / "documents")
    policy_bytes = POLICY.read_bytes()
    clause_version = archive.save(policy_bytes)
    history = new_history(engine)
    rows = []
    for case in cases:
        claim = {"claim_id": f"IMG-{case['id']}", "policy_id": f"POL-IMG-{case['id']}",
                 "incident": {"date": case["incident_date"], "type": case["incident_type"],
                              "description": case["description"]},
                 "estimated_amount_eur": case["declared"], "attachments": case["_references"]}
        policy = {"policy_id": claim["policy_id"], "product": "synthetic-image-holdout",
                  "effective_from": case["effective_from"], "effective_to": case["effective_to"],
                  "coverage": case["coverage"], "deductible_eur": case["deductible"]}
        started = perf_counter()
        row = {"id": case["id"]}
        try:
            store = intake(claim, policy, case["_references"], engine=engine, fixture_dir=case["_folder"],
                           archive=archive, history=history)
            intake_ms = (perf_counter() - started) * 1000
            enriched, decision, timings = assess(store, policy_bytes.decode("utf-8"), engine=engine,
                                                 clause_version=clause_version)
            index = {fact["evidence_id"] for fact in enriched["evidences"]}
            cited = set(decision["citations"]) | {ref for key in ("reasons", "discrepancies", "review_requests")
                                                  for item in decision[key] for ref in item["citations"]}
            row.update({
                "observed": {"decision": decision["decision"], "route": decision["route"],
                             "payout": decision["eligible_amount_eur"]},
                "fraud_score": decision["fraud_score"], "fraud_signals": decision["fraud_signals"],
                "reasons": [(reason["code"], reason["status"]) for reason in decision["reasons"]],
                "review_requests": [request["message"] for request in decision["review_requests"]],
                "citations": len(cited), "unresolved_citations": sorted(cited - index),
                "image_facts": [{"kind": fact["attributes"]["kind"], "ref": fact["source_ref"],
                                 "value": fact["attributes"].get("value")}
                                for fact in enriched["evidences"] if fact["source_type"] == "image"
                                and fact["attributes"]["kind"] != "image_check"],
                "ms": {"intake": intake_ms, **timings, "total": (perf_counter() - started) * 1000}, "error": None,
            })
        except Exception as exc:  # noqa: BLE001
            row.update({"observed": {"decision": None, "route": "error", "payout": None},
                        "error": f"{type(exc).__name__}: {exc}", "ms": {"total": (perf_counter() - started) * 1000}})
        rows.append(row)
    return rows, getattr(history, "comparisons", [])


def run(suite, output):
    suite_dir, engines = SUITES[suite]
    lock = verify(suite_dir)
    cases = json.loads((suite_dir / "inputs.json").read_text(encoding="utf-8"))["cases"]
    build_fixtures(cases, output / "fixtures")
    results = {engine: run_engine(cases, engine, output / engine) for engine in engines}
    for engine, (rows, comparisons) in results.items():
        (output / engine).mkdir(parents=True, exist_ok=True)
        (output / engine / "predictions.json").write_text(json.dumps({"rows": rows, "comparisons": comparisons},
                                                                     indent=2), encoding="utf-8")
    labels = json.loads((suite_dir / "labels.json").read_text(encoding="utf-8"))
    report = {"suite": suite, "lock": lock, "engines": {}}
    for engine, (rows, comparisons) in results.items():
        report["engines"][engine] = {"version": engine_version(engine), "summary": score(rows, labels),
                                     "rows": rows, "comparisons": comparisons}
    (output / "image-holdout.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--suite", choices=tuple(SUITES), default="fresh")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = args.output or Path(f"data/raw/vericlaim-image-holdout-{args.suite}")
    report = run(args.suite, output)
    for engine, result in report["engines"].items():
        summary = result["summary"]
        print(f"== {engine}")
        print(f"  outcomes {summary['outcome_matches']}/{summary['cases']}; missed reviews {summary['missed_reviews']}; "
              f"unnecessary escalations {summary['unnecessary_escalations']}")
        print(f"  fraud routing {summary['fraud_routing']}; review rate {summary['human_review_rate']}")
        print(f"  photo extraction {summary['photo_extraction']}; unresolved citations {summary['unresolved_citations']}; "
              f"errors {summary['errors']}; latency {summary['latency_ms']}")
        for row in result["rows"]:
            if not row["match"]:
                print(f"  {row['id']}: observed {row['observed']} expected {row['expected']}")
    print(output / "image-holdout.json")


if __name__ == "__main__":
    main()

"""Locked photo holdout: compare narrative-review-v6 (photos ignored) with image-evidence-v7.

    python -m vericlaim.image_holdout [--output data/raw/vericlaim-image-holdout]

Inputs, labels and the rule files are verified against ``data/synthetic-holdout-images/lock.json``
before anything runs. Fixtures (car photos, VehiDE-style annotations, estimates) are generated
from ``inputs.json`` into the output folder. Cases run in submission order because photo history
accumulates across claims; labels are only read after every prediction has been written.
"""

from __future__ import annotations

import argparse
import io
import json
import random
import statistics
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from vericlaim.intake.archive import DocumentArchive
from vericlaim.intake.images import ImageHistory
from vericlaim.pipeline import ROOT, assess, engine_version, intake


SUITE = ROOT / "data" / "synthetic-holdout-images"
POLICY = ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
ENGINES = ("narrative-review-v6", "image-evidence-v7")
REVIEW_ROUTES = {"human_review", "fraud_review"}


def _digest(path):
    return sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify_lock():
    lock = json.loads((SUITE / "lock.json").read_text(encoding="utf-8"))
    checks = {"inputs.json": lock["input_sha256"], "labels.json": lock["label_sha256"]}
    for name, expected in checks.items():
        if _digest(SUITE / name) != expected:
            raise ValueError(f"{name} differs from the locked version")
    for relative, expected in lock["rules"].items():
        if _digest(ROOT / relative) != expected:
            raise ValueError(f"{relative} differs from the locked rule version")
    return lock


# --------------------------------------------------------------------------- fixtures

def _draw_car(view, damages, *, car, background, seed):
    from PIL import Image, ImageDraw

    rng = random.Random(seed)
    width, height = 960, 640
    image = Image.new("RGB", (width, height), background)
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 470, width, height], fill=tuple(max(0, c - 40) for c in image.getpixel((0, 0))))
    for _ in range(12):  # background texture so different scenes do not hash alike
        x, y = rng.randrange(width), rng.randrange(440)
        r = rng.randrange(8, 60)
        shade = tuple(min(255, max(0, c + rng.randrange(-45, 45))) for c in image.getpixel((0, 0)))
        draw.ellipse([x - r, y - r, x + r, y + r], fill=shade)
    boxes = []
    if view in ("front", "rear"):
        draw.rounded_rectangle([230, 230, 730, 470], radius=40, fill=car, outline="#1d1d1d", width=6)
        draw.polygon([(300, 230), (360, 140), (600, 140), (660, 230)], fill="#9fb8c4", outline="#1d1d1d")
        lamp = "#f5f0c8" if view == "front" else "#c0322b"
        draw.ellipse([260, 300, 340, 350], fill=lamp)
        draw.ellipse([620, 300, 700, 350], fill=lamp)
        draw.rectangle([250, 420, 710, 455], fill="#555555")
        draw.ellipse([255, 440, 335, 520], fill="#222222")
        draw.ellipse([625, 440, 705, 520], fill="#222222")
        spots = [(480, 435), (300, 325), (660, 325), (420, 380)]
    else:
        flip = view.startswith("right")
        body = [120, 280, 840, 450]
        draw.rounded_rectangle(body, radius=40, fill=car, outline="#1d1d1d", width=6)
        roof = [(270, 280), (340, 180), (620, 180), (700, 280)]
        draw.polygon([(width - x, y) for x, y in roof] if flip else roof, fill="#9fb8c4", outline="#1d1d1d")
        for cx in (250, 710):
            draw.ellipse([cx - 60, 400, cx + 60, 520], fill="#222222")
        spots = [(400, 360), (560, 360), (180 if not flip else 780, 330)]
    for index, damage in enumerate(damages):
        cx, cy = spots[index % len(spots)]
        cx += rng.randrange(-20, 20)
        cy += rng.randrange(-10, 10)
        kind = damage["class"]
        if kind == "tray_son":
            points = [(cx - 70 + 20 * step, cy + (12 if step % 2 else -12)) for step in range(8)]
            draw.line(points, fill="#e8e8e8", width=5)
            box = [cx - 75, cy - 18, cx + 75, cy + 18]
        elif kind == "be_den":
            draw.ellipse([cx - 40, cy - 25, cx + 40, cy + 25], fill="#333333")
            draw.line([(cx - 35, cy - 20), (cx + 30, cy + 22)], fill="#dddddd", width=4)
            box = [cx - 42, cy - 27, cx + 42, cy + 27]
        else:
            draw.ellipse([cx - 55, cy - 35, cx + 55, cy + 35], fill="#3a3a3a", outline="#111111", width=4)
            box = [cx - 57, cy - 37, cx + 57, cy + 37]
        boxes.append(box)
    return image, boxes


def _save_image(image, fmt, exif_date):
    from PIL import Image

    buffer = io.BytesIO()
    if fmt == "png":
        image.save(buffer, "PNG")
    else:
        exif = Image.Exif()
        if exif_date:
            stamp = exif_date.replace("-", ":") + " 10:15:00"
            exif[306] = stamp
            exif.get_ifd(0x8769)[36867] = stamp
        image.save(buffer, "JPEG", quality=88, exif=exif)
    return buffer.getvalue()


def _annotation(photo, boxes, style):
    regions = []
    for damage, (x0, y0, x1, y1) in zip(photo["damages"], boxes):
        xs, ys = [x0, x1, x1, x0], [y0, y0, y1, y1]
        if style == "via":
            regions.append({"shape_attributes": {"name": "polygon", "all_points_x": xs, "all_points_y": ys},
                            "region_attributes": {"class": damage["class"]}})
        else:
            regions.append({"all_x": xs, "all_y": ys, "class": damage["class"]})
    entry = {"name" if style == "vehide" else "filename": photo["name"], "view": photo["view"], "regions": regions}
    return {photo["name"]: entry}


def build_fixtures(cases, root):
    generated = {}
    for number, case in enumerate(cases):
        folder = root / case["id"]
        folder.mkdir(parents=True, exist_ok=True)
        estimate = case["estimate"]
        lines = [f"Devis synthetique {case['id']}", f"Montant total TTC: {estimate['amount']} EUR",
                 f"Date du devis: {estimate['date']}"]
        if estimate.get("zone"):
            lines.append(f"Zone: {estimate['zone']}")
        (folder / "estimate.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        references = ["estimate.txt"]
        for index, photo in enumerate(case["photos"]):
            target = folder / photo["name"]
            if "copy_of" in photo:
                source_id, source_name = photo["copy_of"].split("/")
                raw, sidecar = generated[(source_id, source_name)]
                if photo.get("transform") == "resize-recompress":
                    from PIL import Image

                    with Image.open(io.BytesIO(raw)) as original:
                        smaller = original.convert("RGB").resize(
                            (int(original.width * 0.7), int(original.height * 0.7)))
                    raw = _save_image(smaller, "jpeg", None)
            else:
                image, boxes = _draw_car(photo["view"], photo["damages"], car=photo.get("car", "#b8b8b8"),
                                         background=photo.get("background", "#cfe0e8"),
                                         seed=f"{case['id']}-{index}")
                raw = _save_image(image, photo["format"], photo.get("exif_date"))
                sidecar = (_annotation(photo, boxes, photo["annotation"])
                           if photo["annotation"] in ("vehide", "via") else None)
                generated[(case["id"], photo["name"])] = (raw, sidecar)
            if photo.get("corrupt"):
                raw = raw[: len(raw) // 3]
            target.write_bytes(raw)
            if sidecar is not None:
                entry = next(iter(sidecar.values()))
                key = "name" if "name" in entry else "filename"
                renamed = {photo["name"]: {**entry, key: photo["name"]}}
                (folder / (photo["name"] + ".annotations.json")).write_text(json.dumps(renamed, indent=2),
                                                                            encoding="utf-8")
            references.append(photo["name"])
        case["_references"] = references
        case["_folder"] = folder


# --------------------------------------------------------------------------- run and score

def run_engine(cases, engine, output):
    archive = DocumentArchive(output / "documents")
    policy_bytes = POLICY.read_bytes()
    clause_version = archive.save(policy_bytes)
    history = ImageHistory()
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
            index = {fact["evidence_id"]: fact for fact in enriched["evidences"]}
            cited = set(decision["citations"]) | {ref for key in ("reasons", "discrepancies", "review_requests")
                                                  for item in decision[key] for ref in item["citations"]}
            row.update({
                "observed": {"decision": decision["decision"], "route": decision["route"],
                             "payout": decision["eligible_amount_eur"]},
                "fraud_score": decision["fraud_score"], "fraud_signals": decision["fraud_signals"],
                "reasons": [(reason["code"], reason["status"]) for reason in decision["reasons"]],
                "review_requests": [request["message"] for request in decision["review_requests"]],
                "citations": len(cited), "unresolved_citations": sorted(cited - index.keys()),
                "image_facts": [{"kind": fact["attributes"]["kind"], "ref": fact["source_ref"],
                                 "value": fact["attributes"].get("value")}
                                for fact in enriched["evidences"] if fact["source_type"] == "image"
                                and fact["attributes"]["kind"] != "image_check"],
                "ms": {"intake": intake_ms, **timings, "total": (perf_counter() - started) * 1000},
                "error": None,
            })
        except Exception as exc:  # noqa: BLE001 - errors are scored, not hidden
            row.update({"observed": {"decision": None, "route": "error", "payout": None},
                        "error": f"{type(exc).__name__}: {exc}", "ms": {"total": (perf_counter() - started) * 1000}})
        rows.append(row)
    return rows


def _photo_scores(row, label):
    facts = row.get("image_facts", [])
    scores = []
    for expected in label["photos"]:
        name = expected["photo"]
        mine = [fact for fact in facts if fact["ref"].split("#")[0] == name]
        readable = any(fact["kind"] == "image_file" for fact in mine)
        damage = next((fact["value"] for fact in mine if fact["kind"] == "image_damage"), None)
        captured = next((fact["value"] for fact in mine if fact["kind"] == "image_capture_date"), None)
        scores.append({
            "photo": name,
            "readable": readable == expected["readable"],
            "analyzable": None if not expected["readable"] else (damage is not None) == expected["analyzable"],
            "damage_visible": (None if not expected.get("analyzable") else
                               damage is not None and damage["visible"] == expected["damage_visible"]),
            "capture_date": None if not expected["readable"] else captured == expected.get("capture_date"),
        })
    return scores


def score(rows, labels):
    for row in rows:
        label = labels[row["id"]]
        row["expected"] = {key: label[key] for key in ("decision", "route", "payout")}
        row["match"] = row["observed"] == row["expected"]
        row["photo_scores"] = _photo_scores(row, label)
    total = len(rows)
    expected_review = [row for row in rows if row["expected"]["route"] in REVIEW_ROUTES]
    expected_auto = [row for row in rows if row["expected"]["route"] == "automatic"]
    fraud_expected = {row["id"] for row in rows if row["expected"]["route"] == "fraud_review"}
    fraud_observed = {row["id"] for row in rows if row["observed"]["route"] == "fraud_review"}
    tp = len(fraud_expected & fraud_observed)
    times = sorted(row["ms"]["total"] for row in rows)
    photo = [item for row in rows for item in row["photo_scores"]]

    def rate(field):
        values = [item[field] for item in photo if item[field] is not None]
        return {"correct": sum(values), "total": len(values)}

    return {
        "cases": total,
        "outcome_matches": sum(row["match"] for row in rows),
        "route_matches": sum(row["observed"]["route"] == row["expected"]["route"] for row in rows),
        "missed_reviews": sorted(row["id"] for row in expected_review if row["observed"]["route"] == "automatic"),
        "unnecessary_escalations": sorted(row["id"] for row in expected_auto if row["observed"]["route"] in REVIEW_ROUTES),
        "human_review_rate": round(sum(row["observed"]["route"] in REVIEW_ROUTES for row in rows) / total, 3),
        "fraud_routing": {"true_positive": tp, "false_positive": len(fraud_observed - fraud_expected),
                          "false_negative": len(fraud_expected - fraud_observed),
                          "precision": round(tp / len(fraud_observed), 3) if fraud_observed else None,
                          "recall": round(tp / len(fraud_expected), 3) if fraud_expected else None},
        "unresolved_citations": sum(len(row.get("unresolved_citations", [])) for row in rows),
        "errors": sorted(row["id"] for row in rows if row["error"]),
        "mismatches": sorted(row["id"] for row in rows if not row["match"]),
        "photo_extraction": {field: rate(field) for field in ("readable", "analyzable", "damage_visible", "capture_date")},
        "latency_ms": {"mean": round(statistics.mean(times), 2), "p95": round(times[int(0.95 * (len(times) - 1))], 2),
                       "max": round(times[-1], 2)},
    }


def run(output):
    lock = verify_lock()
    manifest = json.loads((SUITE / "inputs.json").read_text(encoding="utf-8"))
    cases = manifest["cases"]
    build_fixtures(cases, output / "fixtures")
    report = {"lock": lock, "engines": {}}
    predictions = {engine: run_engine(cases, engine, output / engine) for engine in ENGINES}
    for engine, rows in predictions.items():  # every prediction exists before labels are opened
        (output / engine).mkdir(parents=True, exist_ok=True)
        (output / engine / "predictions.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    labels = json.loads((SUITE / "labels.json").read_text(encoding="utf-8"))
    for engine, rows in predictions.items():
        summary = score(rows, labels)
        report["engines"][engine] = {"version": engine_version(engine), "summary": summary, "rows": rows}
    (output / "image-holdout.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=Path("data/raw/vericlaim-image-holdout"))
    args = parser.parse_args()
    report = run(args.output)
    for engine, result in report["engines"].items():
        summary = result["summary"]
        print(f"== {engine}")
        print(f"  outcomes {summary['outcome_matches']}/{summary['cases']}, routes {summary['route_matches']}/{summary['cases']}")
        print(f"  missed reviews {summary['missed_reviews']}, unnecessary escalations {summary['unnecessary_escalations']}")
        print(f"  fraud routing {summary['fraud_routing']}")
        print(f"  photo extraction {summary['photo_extraction']}")
        print(f"  unresolved citations {summary['unresolved_citations']}, errors {summary['errors']}")
        print(f"  latency {summary['latency_ms']}")
        for row in result["rows"]:
            if not row["match"]:
                print(f"  {row['id']}: observed {row['observed']} expected {row['expected']}")
    print(args.output / "image-holdout.json")


if __name__ == "__main__":
    main()

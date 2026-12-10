"""Evaluate frozen photo engines on a new locked crop and camera-view suite."""

import argparse
import json
from pathlib import Path

from PIL import Image, ImageEnhance

from vericlaim.image_holdout import POLICY, _digest, _save_image, score
from vericlaim.image_holdout_v8 import FRESH, build_fixtures, verify
from vericlaim.image_retest import BASELINE, CANDIDATE, _run_engine
from vericlaim.engines import engine_version
from vericlaim.pipeline import ROOT


SUITE = ROOT / "data" / "synthetic-holdout-photo-views"
DEFAULT_OUTPUT = Path("data/raw/vericlaim-photo-holdout")


def _edit_photo(path, edit):
    with Image.open(path) as original:
        image = original.convert("RGB")
    dx = dy = 0
    shear = edit.get("shear", 0)
    center = image.height / 2
    if borders := edit.get("crop"):
        dx, dy, right, bottom = [int(size * part) for size, part in
                                 zip((*image.size, *image.size), borders, strict=True)]
        image = image.crop((dx, dy, image.width - right, image.height - bottom))
    if shear:
        image = image.transform(image.size, Image.Transform.AFFINE, (1, -shear, shear * center, 0, 1, 0),
                                resample=Image.Resampling.BICUBIC, fillcolor=image.getpixel((0, 0)))
    if brightness := edit.get("brightness"):
        image = ImageEnhance.Brightness(image).enhance(brightness)
    path.write_bytes(_save_image(image, "jpeg", None))
    sidecar = path.with_name(path.name + ".annotations.json")
    if sidecar.exists():
        document = json.loads(sidecar.read_bytes())
        for region in document[path.name]["regions"]:
            shape = region.get("shape_attributes", region)
            x_key, y_key = ("all_points_x", "all_points_y") if "shape_attributes" in region else ("all_x", "all_y")
            shape[x_key] = [round(x - dx + shear * (y - center)) for x, y in zip(shape[x_key], shape[y_key], strict=True)]
            shape[y_key] = [y - dy for y in shape[y_key]]
        sidecar.write_text(json.dumps(document, indent=2), encoding="utf-8")


def _verify_lock():
    verify(FRESH)
    parent = FRESH / "image-evidence-v9.lock.json"
    previous = json.loads(parent.read_bytes())
    lock = json.loads((SUITE / "lock.json").read_bytes())
    if (lock["previous_v9_sha256"] != _digest(parent)
            or previous["parent_lock_sha256"] != _digest(FRESH / "lock.json")
            or lock["engines"] != [BASELINE, CANDIDATE]):
        raise ValueError("photo engine versions differ from the locked versions")
    checks = {SUITE / "inputs.json": lock["input_sha256"], SUITE / "labels.json": lock["label_sha256"],
              **{ROOT / path: digest for path, digest in (previous["rules"] | lock["rules"]).items()}}
    for path, digest in checks.items():
        if _digest(path) != digest:
            raise ValueError(f"{path} differs from the fresh photo lock")
    return lock, previous


def run(output=DEFAULT_OUTPUT):
    lock, previous = _verify_lock()
    cases = json.loads((SUITE / "inputs.json").read_bytes())["cases"]
    build_fixtures(cases, output / "fixtures")
    for case in cases:
        for photo in case["photos"]:
            if "edit" in photo:
                _edit_photo(case["_folder"] / photo["name"], photo["edit"])
    runs = {engine: _run_engine(cases, engine, output / engine) for engine in (BASELINE, CANDIDATE)}
    labels = json.loads((SUITE / "labels.json").read_bytes())
    baseline_version = engine_version(BASELINE)
    candidate_version = {"name": CANDIDATE, "sources": {**baseline_version["sources"], **previous["rules"]}}
    report = {"suite": lock["suite"], "lock": lock, "engines": {}}
    for version in (baseline_version, candidate_version):
        rows = runs[version["name"]]
        report["engines"][version["name"]] = {"version": version, "summary": score(rows, labels), "rows": rows}
        for row in rows:
            row["reference_rationale"] = labels[row["id"]]["rationale"]
    (output / "photo-retest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    for engine, result in run(args.output)["engines"].items():
        summary = result["summary"]
        print(f"{engine}: {summary['outcome_matches']}/{summary['cases']}, "
              f"missed {summary['missed_reviews']}, unnecessary {summary['unnecessary_escalations']}, "
              f"unresolved citations {summary['unresolved_citations']}")


if __name__ == "__main__":
    main()

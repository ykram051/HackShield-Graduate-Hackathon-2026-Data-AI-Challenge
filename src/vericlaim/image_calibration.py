"""Calibrate the v8 near-duplicate threshold on a development set that no holdout uses.

    python -m vericlaim.image_calibration

Positives: the same generated photo after resizing (50-90 %), JPEG recompression (quality 55-90),
a small crop (up to 4 %) or a brightness shift. Negatives: distinct scenes with the same view and
car template, including identical damage layouts. Seeds start with ``dev-`` so they never collide
with holdout fixtures. The script prints both distributions and the chosen margin.
"""

import io
import json
import random

from PIL import Image, ImageEnhance

from vericlaim.image_holdout import _draw_car
from vericlaim.intake.image_match import MAX_DISTANCE, distance, signature
from vericlaim.intake.images import difference_hash


VIEWS = ("front", "rear", "left side", "right side")
CLASSES = ("mop_lom", "tray_son", "be_den")


def _scene(rng, tag):
    view = rng.choice(VIEWS)
    damages = [{"class": rng.choice(CLASSES)} for _ in range(rng.randrange(0, 3))]
    car = "#%02x%02x%02x" % tuple(rng.randrange(60, 220) for _ in range(3))
    background = "#%02x%02x%02x" % tuple(rng.randrange(170, 240) for _ in range(3))
    image, _ = _draw_car(view, damages, car=car, background=background, seed=tag)
    return view, damages, image


def _jpeg(image, quality):
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


def _transform(rng, image):
    choice = rng.choice(("resize", "crop", "brightness", "resize"))
    if choice == "resize":
        scale = rng.uniform(0.5, 0.9)
        image = image.resize((int(image.width * scale), int(image.height * scale)))
    elif choice == "crop":
        dx, dy = int(image.width * rng.uniform(0, 0.04)), int(image.height * rng.uniform(0, 0.04))
        image = image.crop((dx, dy, image.width - dx, image.height - dy))
    else:
        image = ImageEnhance.Brightness(image).enhance(rng.uniform(0.9, 1.1))
    return _jpeg(image, rng.randrange(55, 91)), choice


def _features(raw):
    with Image.open(io.BytesIO(raw)) as image:
        return difference_hash(image), signature(raw)


def calibrate(pairs=200, seed=7):
    rng = random.Random(seed)
    positives, negatives = [], []
    for index in range(pairs):
        _, _, image = _scene(rng, f"dev-pos-{index}")
        original = _jpeg(image, 88)
        copy, kind = _transform(rng, image)
        (h1, t1), (h2, t2) = _features(original), _features(copy)
        positives.append({"kind": kind, "bits": bin(int(h1, 16) ^ int(h2, 16)).count("1"),
                          "v8": distance(t1, t2)})
    for index in range(pairs):
        view, damages, first = _scene(rng, f"dev-neg-a-{index}")
        # Same view and damage layout, different scene and colour: the hardest negatives for v7.
        car = "#%02x%02x%02x" % tuple(rng.randrange(60, 220) for _ in range(3))
        second, _ = _draw_car(view, damages, car=car, background="#cfe0e8", seed=f"dev-neg-b-{index}")
        (h1, t1), (h2, t2) = _features(_jpeg(first, 88)), _features(_jpeg(second, 88))
        negatives.append({"bits": bin(int(h1, 16) ^ int(h2, 16)).count("1"), "v8": distance(t1, t2)})
    return positives, negatives


def main():
    positives, negatives = calibrate()

    def describe(values):
        values = sorted(values)
        return {"min": round(values[0], 2), "p5": round(values[len(values) // 20], 2),
                "median": round(values[len(values) // 2], 2), "p95": round(values[int(len(values) * 0.95)], 2),
                "max": round(values[-1], 2)}

    report = {
        "pairs": {"positives": len(positives), "negatives": len(negatives)},
        "negatives_v8_distance": describe([n["v8"] for n in negatives]),
        "positives_v8_distance_by_transform": {
            kind: describe([p["v8"] for p in positives if p["kind"] == kind])
            for kind in sorted({p["kind"] for p in positives})},
        "v7 dHash<=6 bits": {"missed_copies": sum(p["bits"] > 6 for p in positives),
                             "false_matches": sum(n["bits"] <= 6 for n in negatives)},
    }
    for threshold in (0.03, 0.04, MAX_DISTANCE, 0.06, 0.08):
        report[f"v8 distance<={threshold}"] = {
            "missed_copies": sum(p["v8"] > threshold for p in positives),
            "missed_by_transform": {kind: sum(p["v8"] > threshold for p in positives if p["kind"] == kind)
                                    for kind in sorted({p["kind"] for p in positives})},
            "false_matches": sum(n["v8"] <= threshold for n in negatives)}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

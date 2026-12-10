"""Image specialist: turn claim photos into citable EvidenceStore facts.

The specialist never decides. It records what can be read from each photo:

* file identity: format, size, SHA-256 and a 64-bit difference hash (dHash) for raster images;
* capture date from EXIF ``DateTimeOriginal`` (or ``DateTime``) when present;
* damage observations from a pluggable analyzer:
  - ``vehide-annotations``: a VehiDE / VIA style sidecar ``<photo>.annotations.json``;
  - ``svg-caption``: the ``<title>``/``<desc>`` of the synthetic SVG fixtures in ``data/sample-claim``;
  - any callable passed through ``analyzers`` (for example a detector trained on VehiDE);
* reuse of the same or a near-identical photo in a previously submitted claim (``ImageHistory``).

Photos that are missing, unreadable or that no analyzer understands are recorded explicitly,
so downstream checks can route them instead of silently ignoring them.
"""

from __future__ import annotations

import io
import json
import re
from copy import deepcopy
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree

from vericlaim.evidence_store import validate_evidence_store

from .evidence import _fact

try:  # Pillow is already required for the PDF fixtures.
    from PIL import Image, UnidentifiedImageError
except ImportError:  # pragma: no cover - documented requirement
    Image = None
    UnidentifiedImageError = OSError


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".svg"}
IMAGE_KINDS = {"image_file", "image_unreadable", "image_view", "image_damage", "image_unanalyzed",
               "image_capture_date", "image_prior_use"}
NEAR_DUPLICATE_BITS = 6

# VehiDE annotates seven damage classes with Vietnamese labels. English labels are accepted too.
VEHIDE_CLASSES = {
    "tray_son": "scratch",
    "mop_lom": "dent",
    "rach": "tear",
    "be_den": "broken_lamp",
    "vo_kinh": "broken_glass",
    "mat_bo_phan": "missing_part",
    "thung": "puncture",
}
_ENGLISH = set(VEHIDE_CLASSES.values()) | {"crack", "damage"}
_NO_DAMAGE = re.compile(
    r"\b(?:sans dommage|aucun dommage|no (?:visible |notable )?damage|undamaged|intact[e]?s?)\b", re.IGNORECASE
)
_DAMAGE = re.compile(
    r"\b(?:dommage|damage[d]?|zone rouge|rayure|enfonc\w*|bosse|dent(?:ed)?|scratch(?:ed)?|"
    r"broken|cass\w*|fissur\w*|crack(?:ed)?)\b", re.IGNORECASE,
)


_VIEW_TERMS = (
    ("front", r"\b(?:front|avant|face|frontal[e]?)\b"),
    ("rear", r"\b(?:rear|back|arri[eè]re)\b"),
    ("left", r"\b(?:left|gauche)\b"),
    ("right", r"\b(?:right|droit[e]?)\b"),
    ("side", r"\b(?:side|c[oô]t[eé]|lat[eé]ral[e]?)\b"),
)


def view_terms(text):
    """Vehicle areas named in a caption, ignoring negations (a view of an intact bumper is still a front view)."""
    return " ".join(area for area, pattern in _VIEW_TERMS if re.search(pattern, text or "", re.IGNORECASE))


class ImageHistory:
    """Photos from previously submitted claims, in submission order."""

    def __init__(self):
        self._entries = []

    def prior_uses(self, claim_id, sha, dhash):
        matches = []
        for entry in self._entries:
            if entry["claim_id"] == claim_id:
                continue
            if entry["sha256"] == sha:
                matches.append({**entry, "match": "exact", "distance": 0})
            elif dhash and entry["dhash"]:
                distance = bin(int(dhash, 16) ^ int(entry["dhash"], 16)).count("1")
                if distance <= NEAR_DUPLICATE_BITS:
                    matches.append({**entry, "match": "near_duplicate", "distance": distance})
        return matches

    def record(self, claim_id, incident_date, source_ref, sha, dhash):
        self._entries.append({"claim_id": claim_id, "incident_date": incident_date, "source_ref": source_ref,
                              "sha256": sha, "dhash": dhash})


def difference_hash(image) -> str:
    """64-bit dHash: robust to resizing and recompression, sensitive to content changes."""
    small = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    pixels = list(small.getdata())
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (pixels[row * 9 + col] > pixels[row * 9 + col + 1])
    return f"{bits:016x}"


def _exif_date(image):
    try:
        exif = image.getexif()
    except Exception:  # noqa: BLE001 - corrupt EXIF is treated as absent
        return None
    raw = exif.get_ifd(0x8769).get(36867) if exif else None
    raw = raw or (exif.get(306) if exif else None)
    if not isinstance(raw, str):
        return None
    try:
        return datetime.strptime(raw.strip()[:19], "%Y:%m:%d %H:%M:%S").date().isoformat()
    except ValueError:
        return None


def _read_raster(raw):
    if Image is None:
        raise ValueError("Pillow is unavailable")
    with Image.open(io.BytesIO(raw)) as probe:
        probe.verify()
    with Image.open(io.BytesIO(raw)) as image:
        image.load()
        return {"format": (image.format or "unknown").lower(), "width": image.width, "height": image.height,
                "dhash": difference_hash(image), "capture_date": _exif_date(image)}


def _read_svg(raw):
    root = ElementTree.fromstring(raw)
    if not root.tag.endswith("svg"):
        raise ValueError("not an SVG document")

    def size(name):
        match = re.match(r"\s*([0-9.]+)", root.get(name, ""))
        return int(float(match[1])) if match else None

    text = [element.text.strip() for element in root.iter()
            if element.tag.rsplit("}", 1)[-1] in ("title", "desc") and element.text and element.text.strip()]
    return {"format": "svg", "width": size("width"), "height": size("height"), "dhash": None,
            "capture_date": None, "caption": " ".join(text)}


def _region_label(region):
    attributes = region.get("region_attributes") if isinstance(region.get("region_attributes"), dict) else {}
    for source in (region, attributes):
        for key in ("class", "label", "name", "damage"):
            value = source.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def _region_box(region):
    shape = region.get("shape_attributes") if isinstance(region.get("shape_attributes"), dict) else region
    xs = shape.get("all_points_x") or shape.get("all_x")
    ys = shape.get("all_points_y") or shape.get("all_y")
    if isinstance(xs, list) and isinstance(ys, list) and xs and ys:
        return [min(xs), min(ys), max(xs), max(ys)]
    if all(isinstance(shape.get(key), (int, float)) for key in ("x", "y", "width", "height")):
        return [shape["x"], shape["y"], shape["x"] + shape["width"], shape["y"] + shape["height"]]
    return None


def vehide_annotation_analyzer(path: Path, raw: bytes, meta: dict):
    """Read damage regions from a VehiDE / VIA style sidecar next to the photo."""
    sidecar = path.with_name(path.name + ".annotations.json")
    if not sidecar.exists():
        return None
    data_bytes = sidecar.read_bytes()
    data = json.loads(data_bytes)
    entry = data
    if isinstance(data, dict) and "regions" not in data:
        entry = next((value for value in data.values() if isinstance(value, dict)
                      and value.get("filename", value.get("name")) == path.name), None)
        if entry is None:
            raise ValueError(f"annotation file has no entry for {path.name}")
    regions = entry.get("regions", [])
    if isinstance(regions, dict):
        regions = list(regions.values())
    damages = []
    for region in regions:
        label = _region_label(region) if isinstance(region, dict) else None
        if label is None:
            raise ValueError("annotation region without a class label")
        damage = VEHIDE_CLASSES.get(label, label if label in _ENGLISH else None)
        if damage is None:
            raise ValueError(f"unknown damage class {label!r}")
        damages.append({"type": damage, "label": label, "box": _region_box(region),
                        "location": region.get("location") or (region.get("region_attributes") or {}).get("location")})
    view = entry.get("view")
    location = view_terms(" ".join(filter(None, [view, *(item["location"] for item in damages)])))
    return {
        "analyzer": "vehide-annotations",
        "view": view,
        "damage": {"visible": bool(damages), "types": sorted({item["type"] for item in damages}),
                   "regions": len(damages)},
        "location_text": location or None,
        "regions": damages,
        "source_bytes": data_bytes,
        "source_name": sidecar.name,
    }


def svg_caption_analyzer(path: Path, raw: bytes, meta: dict):
    """Synthetic fixtures only: the SVG title/description stands in for a vision model's caption."""
    caption = meta.get("caption")
    if meta.get("format") != "svg" or not caption:
        return None
    visible = bool(_DAMAGE.search(caption)) and not _NO_DAMAGE.search(caption)
    return {
        "analyzer": "svg-caption",
        "view": view_terms(caption) or None,
        "damage": {"visible": visible, "types": ["unspecified"] if visible else [], "regions": int(visible)},
        "location_text": view_terms(caption) or None,
        "regions": [],
    }


DEFAULT_ANALYZERS = (vehide_annotation_analyzer, svg_caption_analyzer)


def is_image(reference) -> bool:
    return Path(str(reference)).suffix.lower() in IMAGE_SUFFIXES


def add_image_evidence(store, attachments, *, fixture_dir, archive=None, history=None,
                       analyzers=DEFAULT_ANALYZERS):
    """Return a copy of an intake EvidenceStore with one block of facts per photo attachment."""
    validate_evidence_store(store)
    result = deepcopy(store)
    claim_id = result["claim_id"]
    incident_date = next((fact["attributes"]["value"] for fact in result["evidences"]
                          if fact.get("attributes", {}).get("kind") == "incident_date"), None)
    if any(fact.get("attributes", {}).get("kind") in IMAGE_KINDS for fact in result["evidences"]):
        raise ValueError("image evidence is already present in this snapshot")
    facts = []
    seen = set()
    for reference in dict.fromkeys(ref for ref in attachments if is_image(ref)):
        ref = Path(reference).as_posix()
        path = Path(fixture_dir) / reference
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            facts.append(_fact(claim_id, "image", ref, "image_unreadable", "missing"))
            continue
        digest = sha256(raw).hexdigest()
        try:
            meta = _read_svg(raw) if path.suffix.lower() == ".svg" else _read_raster(raw)
        except Exception:  # noqa: BLE001 - every decoding failure is an observable evidence fact
            facts.append(_fact(claim_id, "image", ref, "image_unreadable", "undecodable", document_sha256=digest))
            continue
        version = archive.save(raw) if archive is not None else None
        provenance = {"document_sha256": digest, "document_version": version}
        facts.append(_fact(claim_id, "image", ref, "image_file", meta["format"], **provenance,
                           width=meta["width"], height=meta["height"], dhash=meta["dhash"]))
        if meta["capture_date"]:
            facts.append(_fact(claim_id, "image", f"{ref}#exif", "image_capture_date", meta["capture_date"],
                               **provenance))
        observation = None
        failure = None
        for analyzer in analyzers:
            try:
                observation = analyzer(path, raw, meta)
            except Exception as exc:  # noqa: BLE001 - an invalid analyzer output is rejected, not trusted
                failure = f"{getattr(analyzer, '__name__', 'analyzer')}: {exc}"
                observation = None
                break
            if observation:
                break
        if observation:
            observed = {"document_sha256": digest, "document_version": version}
            if observation.get("source_bytes") is not None:
                annotation_version = archive.save(observation["source_bytes"]) if archive is not None else None
                observed = {"document_sha256": sha256(observation["source_bytes"]).hexdigest(),
                            "document_version": annotation_version, "image_sha256": digest}
            location = {"analyzer": observation["analyzer"]}
            if observation.get("location_text"):
                location["location_text"] = observation["location_text"]
            if observation.get("view"):
                facts.append(_fact(claim_id, "image", f"{ref}#view", "image_view", observation["view"],
                                   **observed, **location))
            facts.append(_fact(claim_id, "image", f"{ref}#damage", "image_damage", observation["damage"],
                               **observed, **location,
                               regions=[{key: item[key] for key in ("type", "label", "box", "location")}
                                        for item in observation.get("regions", [])]))
        else:
            facts.append(_fact(claim_id, "image", f"{ref}#damage", "image_unanalyzed",
                               "analyzer_error" if failure else "no_analyzer", **provenance,
                               **({"detail": failure} if failure else {})))
        if history is not None and digest not in seen:
            for prior in history.prior_uses(claim_id, digest, meta["dhash"]):
                facts.append(_fact(claim_id, "image", f"image-history#{prior['claim_id']}", "image_prior_use",
                                   {"claim_id": prior["claim_id"], "incident_date": prior["incident_date"],
                                    "photo": prior["source_ref"], "match": prior["match"],
                                    "distance": prior["distance"]},
                                   image_sha256=digest))
            history.record(claim_id, incident_date, ref, digest, meta["dhash"])
        seen.add(digest)
    result["evidences"].extend(facts)
    validate_evidence_store(result)
    return result

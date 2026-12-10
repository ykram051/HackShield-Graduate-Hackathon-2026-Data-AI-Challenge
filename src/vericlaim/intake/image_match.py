"""image-evidence-v8 photo history: near-duplicates confirmed on normalised colour thumbnails.

v7 flagged any earlier photo within 6 bits of a 64-bit grayscale dHash. Different photos of similar
vehicles taken from the same angle fall inside that distance, and resized copies can fall outside it.
v8 compares every raster photo against the history with a 16x16 RGB thumbnail in which each colour
channel is standardised (zero mean, unit variance). The mean absolute difference between two such
thumbnails is insensitive to resizing, recompression and uniform brightness changes, and keeps colour,
which the grayscale hash discarded. A pair is a near-duplicate at ``MAX_DISTANCE`` or below; the value
was chosen on a development set generated separately from every locked holdout
(``python -m vericlaim.image_calibration``). Exact byte copies are always matched.

Known gap, measured during calibration: crops of more than about 2 % can exceed the threshold.
"""

from __future__ import annotations

import io
import statistics
from hashlib import sha256
from pathlib import Path

from .images import ImageHistory, is_image


MAX_DISTANCE = 0.05
SIZE = (16, 16)


def signature(raw: bytes) -> list[float]:
    from PIL import Image

    with Image.open(io.BytesIO(raw)) as image:
        values = list(image.convert("RGB").resize(SIZE, Image.Resampling.BOX).tobytes())
    result = []
    for channel in range(3):
        plane = values[channel::3]
        mean, spread = statistics.fmean(plane), statistics.pstdev(plane) or 1.0
        result.extend((value - mean) / spread for value in plane)
    return result


def distance(first: list[float], second: list[float]) -> float:
    return sum(abs(a - b) for a, b in zip(first, second)) / len(first)


class VerifiedImageHistory(ImageHistory):
    """Drop-in history for ``add_image_evidence``. Call ``prepare`` with the claim's files first."""

    def __init__(self, *, max_distance=MAX_DISTANCE):
        super().__init__()
        self.max_distance = max_distance
        self._signatures = {}
        self.comparisons = []

    def prepare(self, attachments, fixture_dir):
        for reference in attachments:
            if not is_image(reference) or Path(str(reference)).suffix.lower() == ".svg":
                continue
            try:
                raw = (Path(fixture_dir) / reference).read_bytes()
                digest = sha256(raw).hexdigest()
                if digest not in self._signatures:
                    self._signatures[digest] = signature(raw)
            except Exception:  # noqa: BLE001 - unreadable photos are reported by the specialist itself
                continue

    def prior_uses(self, claim_id, sha, dhash):
        matches = []
        mine = self._signatures.get(sha)
        for entry in self._entries:
            if entry["claim_id"] == claim_id:
                continue
            if entry["sha256"] == sha:
                matches.append({**entry, "match": "exact", "distance": 0})
                continue
            theirs = self._signatures.get(entry["sha256"])
            if mine is None or theirs is None:
                continue
            gap = round(distance(mine, theirs), 4)
            self.comparisons.append({"claim_id": claim_id, "prior": entry["claim_id"], "distance": gap})
            if gap <= self.max_distance:
                # ``distance`` is reported in thousandths so the integer field stays readable.
                matches.append({**entry, "match": "near_duplicate", "distance": int(round(gap * 1000))})
        return matches

"""Confirm a small, centered crop against an earlier photo."""

import io
from hashlib import sha256
from pathlib import Path

from .image_match import VerifiedImageHistory, distance, signature
from .images import is_image


# Keep alignment stricter than the unaligned v8 comparison.
_ALIGNED_LIMIT = 0.025
_CROP_FRACTIONS = (0.005, 0.01, 0.015, 0.02)


class CropAwareHistory(VerifiedImageHistory):
    def __init__(self):
        super().__init__()
        self._crops = {}

    def prepare(self, attachments, fixture_dir):
        from PIL import Image

        for ref in attachments:
            path = Path(fixture_dir) / ref
            if not is_image(ref) or path.suffix.lower() == ".svg":
                continue
            try:
                raw = path.read_bytes()
                digest = sha256(raw).hexdigest()
                if digest in self._signatures:
                    continue
                full = signature(raw)
                with Image.open(io.BytesIO(raw)) as image:
                    rgb = image.convert("RGB")
                crops = {}
                for fraction in _CROP_FRACTIONS:
                    dx, dy = int(rgb.width * fraction), int(rgb.height * fraction)
                    if not (dx and dy) or (dx, dy) in crops:
                        continue
                    stream = io.BytesIO()
                    rgb.crop((dx, dy, rgb.width - dx, rgb.height - dy)).save(stream, format="PNG")
                    crops[dx, dy] = signature(stream.getvalue())
            except (OSError, ValueError, Image.DecompressionBombError):
                continue
            self._signatures[digest] = full
            self._crops[digest] = tuple(crops.values())

    def prior_uses(self, claim_id, sha, dhash):
        matches = super().prior_uses(claim_id, sha, dhash)
        mine = self._signatures.get(sha)
        if mine is None:
            return matches
        matched = {entry["sha256"] for entry in matches}
        for entry in self._entries:
            theirs = entry["sha256"]
            if theirs in matched or entry["claim_id"] == claim_id:
                continue
            gap = min((distance(mine, crop) for crop in self._crops.get(theirs, ())), default=float("inf"))
            if gap <= _ALIGNED_LIMIT:
                matches.append({**entry, "match": "crop_aligned", "distance": round(gap * 1000)})
                matched.add(theirs)
        return matches

"""Verify raster reuse with bounded crop registration and a detail check."""

import io
from hashlib import sha256
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from .image_match import VerifiedImageHistory
from .images import is_image


_SEARCH_SIZE = (48, 32)
_DETAIL_SIZE = (144, 96)
_MAX_MARGIN = 16  # Each margin is measured in 200ths of its image dimension.
_DETAIL_LIMIT = 2.05  # Mean absolute RGB difference after channel normalization.
_SEARCH_LIMIT = 12  # Exclude very different images before refining plausible alignments.


def _normalise(image):
    channels = []
    for channel in image.split():
        stats = ImageStat.Stat(channel)
        mean, spread = stats.mean[0], max(1, stats.stddev[0])
        channels.append(channel.point([min(255, max(0, round(128 + 36 * (value - mean) / spread)))
                                      for value in range(256)]))
    return channels[0] if len(channels) == 1 else Image.merge("RGB", channels)


def _crop_to(image, margins, size):
    left, top, right, bottom = (value / 200 for value in margins)
    return image.transform(size, Image.Transform.EXTENT,
                           (image.width * left, image.height * top,
                            image.width * (1 - right), image.height * (1 - bottom)),
                           Image.Resampling.BILINEAR)


def _gap(left, right):
    return sum(ImageStat.Stat(ImageChops.difference(left, right)).mean) / len(left.getbands())


def registered_distance(current, prior):
    """Align a new image to a crop of the prior image and score the RGB detail."""
    target = _normalise(current.resize(_SEARCH_SIZE, Image.Resampling.BILINEAR).convert("L"))
    source = prior.resize(_DETAIL_SIZE, Image.Resampling.BILINEAR).convert("L")
    cache = {}

    def cost(margins):
        if margins not in cache:
            cache[margins] = _gap(target, _normalise(_crop_to(source, margins, _SEARCH_SIZE)))
        return cache[margins]

    seeds = [(amount,) * 4 for amount in (0, 4, 8, 12)]
    margins = min(seeds, key=cost)
    if cost(margins) > _SEARCH_LIMIT:
        return float("inf"), margins
    for step in (4, 2, 1):
        for _ in range(3):
            options = [margins]
            for index in range(4):
                for offset in (-step, step):
                    value = margins[index] + offset
                    if 0 <= value <= _MAX_MARGIN:
                        options.append(margins[:index] + (value,) + margins[index + 1:])
            best = min(options, key=cost)
            if best == margins:
                break
            margins = best
    detail = _normalise(current.resize(_DETAIL_SIZE, Image.Resampling.BILINEAR))

    def detail_cost(candidate):
        aligned = _normalise(_crop_to(prior, candidate, _DETAIL_SIZE))
        return _gap(detail, aligned)

    for _ in range(5):
        options = [margins]
        for index in range(4):
            for offset in (-1, 1):
                value = margins[index] + offset
                if 0 <= value <= _MAX_MARGIN:
                    options.append(margins[:index] + (value,) + margins[index + 1:])
        best = min(options, key=detail_cost)
        if best == margins:
            break
        margins = best
    return detail_cost(margins), margins


class RegisteredImageHistory(VerifiedImageHistory):
    """Keep byte-identical matches and verify every non-exact match geometrically."""

    def __init__(self):
        super().__init__()
        self._images = {}

    def prepare(self, attachments, fixture_dir):
        for ref in attachments:
            path = Path(fixture_dir) / ref
            if not is_image(ref) or path.suffix.lower() == ".svg":
                continue
            try:
                raw = path.read_bytes()
                key = sha256(raw).hexdigest()
                if key not in self._images:
                    with Image.open(io.BytesIO(raw)) as source:
                        source.thumbnail((360, 360), Image.Resampling.BILINEAR)
                        self._images[key] = source.convert("RGB")
            except (OSError, ValueError, Image.DecompressionBombError):
                continue

    def prior_uses(self, claim_id, sha, dhash):
        matches = super().prior_uses(claim_id, sha, dhash)
        current = self._images.get(sha)
        if current is None:
            return matches
        identified = {entry["sha256"] for entry in matches}
        for entry in self._entries:
            key = entry["sha256"]
            if entry["claim_id"] == claim_id or key in identified or key not in self._images:
                continue
            gap, margins = registered_distance(current, self._images[key])
            if gap != float("inf"):
                self.comparisons.append({"claim_id": claim_id, "prior": entry["claim_id"], "distance": round(gap, 3),
                                         "margins": margins})
            if gap <= _DETAIL_LIMIT:
                method = "registered_crop" if any(margins) else "verified_detail"
                matches.append({**entry, "match": method, "distance": round(gap * 1000)})
                identified.add(key)
        return matches

"""Engine registry for live entry points: the frozen ``pipeline`` engines plus later candidates.

``vericlaim.pipeline`` is hash-locked by the images-v7 holdout, so later engines are added here
without touching it. ``image-evidence-v8`` reuses the v7 specialist, checks and arbiter unchanged
and replaces only the photo history with ``VerifiedImageHistory``.
"""

from __future__ import annotations

from hashlib import sha256

from vericlaim import pipeline


ENGINES = (*pipeline.ENGINES, "image-evidence-v8")
DEFAULT_ENGINE = "image-evidence-v8"
_V8_SOURCES = ["src/vericlaim/intake/image_match.py", "src/vericlaim/engines.py"]


def engine_version(engine: str) -> dict:
    if engine != "image-evidence-v8":
        return pipeline.engine_version(engine)
    version = pipeline.engine_version("image-evidence-v7")
    version["name"] = engine
    version["sources"].update({path: sha256((pipeline.ROOT / path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                               for path in _V8_SOURCES})
    return version


def new_history(engine: str):
    if engine == "image-evidence-v8":
        from vericlaim.intake.image_match import VerifiedImageHistory

        return VerifiedImageHistory()
    from vericlaim.intake.images import ImageHistory

    return ImageHistory()


def intake(claim, policy, attachments, *, engine, fixture_dir, archive=None, history=None, **refs):
    if engine != "image-evidence-v8":
        return pipeline.intake(claim, policy, attachments, engine=engine, fixture_dir=fixture_dir,
                               archive=archive, history=history, **refs)
    from vericlaim.intake.image_match import VerifiedImageHistory

    if history is not None:
        if not isinstance(history, VerifiedImageHistory):
            raise ValueError("image-evidence-v8 requires a VerifiedImageHistory")
        history.prepare(attachments, fixture_dir)
    return pipeline.intake(claim, policy, attachments, engine="image-evidence-v7", fixture_dir=fixture_dir,
                           archive=archive, history=history, **refs)


def assess(intake_store, clause_text, *, engine, **options):
    if engine != "image-evidence-v8":
        return pipeline.assess(intake_store, clause_text, engine=engine, **options)
    store, decision, timings = pipeline.assess(intake_store, clause_text, engine="image-evidence-v7", **options)
    return store, {**decision, "engine": engine}, timings

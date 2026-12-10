"""Versioned assessment pipeline shared by the demo, the results export and the image holdout.

Each engine is a frozen combination of an estimate parser, optional specialists and an arbiter:

========================  ===========  ======  ==========================================
engine                    parser       photos  arbiter
========================  ===========  ======  ==========================================
``base``                  frozen       no      ``decision.arbiter.arbitrate``
``narrative-review-v6``   locale-v3    no      ``decision.narrative_review``
``image-evidence-v7``     locale-v3    yes     ``decision.image_evidence`` (wraps v6)
========================  ===========  ======  ==========================================

Every decision record carries ``engine`` so a snapshot can be traced to the version that produced it.
"""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from time import perf_counter

from vericlaim.decision.arbiter import arbitrate
from vericlaim.decision.checks import enrich_evidence_store
from vericlaim.intake import build_evidence_store


ROOT = Path(__file__).resolve().parents[2]
ENGINES = ("base", "narrative-review-v6", "image-evidence-v7")
DEFAULT_ENGINE = "base"
_SOURCES = {
    "base": ["src/vericlaim/decision/arbiter.py", "src/vericlaim/decision/checks.py",
             "src/vericlaim/intake/evidence.py"],
    "narrative-review-v6": ["src/vericlaim/intake/exact_cent_estimate.py",
                            "src/vericlaim/decision/narrative_review.py"],
    "image-evidence-v7": ["src/vericlaim/intake/images.py", "src/vericlaim/decision/image_evidence.py"],
}


def engine_version(engine: str) -> dict:
    """Name plus SHA-256 of the source files that define the engine (inherited files included)."""
    if engine not in ENGINES:
        raise ValueError(f"unknown engine {engine!r}; choose one of {', '.join(ENGINES)}")
    files = [path for name in ENGINES[: ENGINES.index(engine) + 1] for path in _SOURCES[name]]
    return {"name": engine, "sources": {
        path: sha256((ROOT / path).read_bytes().replace(b"\r\n", b"\n")).hexdigest() for path in files}}


def intake(claim, policy, attachments, *, engine, fixture_dir, archive=None, history=None, **refs):
    """Agent 1 (+ image specialist for v7): validated EvidenceStore with archived provenance."""
    store = build_evidence_store(claim, policy, attachments, fixture_dir=fixture_dir, archive=archive, **refs)
    if engine in ("narrative-review-v6", "image-evidence-v7") and archive is not None:
        from vericlaim.intake.exact_cent_estimate import recover_exact_cent_fields

        store = recover_exact_cent_fields(store, archive)
    if engine == "image-evidence-v7":
        from vericlaim.intake.images import add_image_evidence

        store = add_image_evidence(store, attachments, fixture_dir=fixture_dir, archive=archive, history=history)
    return store


def assess(intake_store, clause_text, *, engine, clause_ref="contracts/auto-policy-synthetic.md",
           clause_version=None, **finding):
    """Checks + arbiter. Returns (enriched store, decision record, timings in ms)."""
    timings = {}
    started = perf_counter()
    store = enrich_evidence_store(intake_store, clause_text, clause_ref=clause_ref,
                                  clause_version=clause_version, **finding)
    if engine == "image-evidence-v7":
        from vericlaim.decision.image_evidence import enrich_image_checks

        store = enrich_image_checks(store, clause_text, clause_ref=clause_ref, clause_version=clause_version)
    timings["checks"] = (perf_counter() - started) * 1000
    started = perf_counter()
    if engine == "image-evidence-v7":
        from vericlaim.decision.image_evidence import arbitrate_with_image_evidence

        decision = arbitrate_with_image_evidence(store)
    elif engine == "narrative-review-v6":
        from vericlaim.decision.narrative_review import arbitrate_with_narrative_review

        decision = {**arbitrate_with_narrative_review(store), "engine": engine}
    elif engine == "base":
        decision = {**arbitrate(store), "engine": engine}
    else:
        raise ValueError(f"unknown engine {engine!r}")
    timings["arbiter"] = (perf_counter() - started) * 1000
    return store, decision, timings

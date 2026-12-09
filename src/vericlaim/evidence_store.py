import json
from pathlib import Path

from jsonschema import Draft202012Validator


_SCHEMA = Path(__file__).resolve().parents[2] / "contracts" / "evidence-store.schema.json"
_VALIDATOR = Draft202012Validator(json.loads(_SCHEMA.read_text(encoding="utf-8")))


class IntakeValidationError(ValueError):
    """An invalid intake request, EvidenceStore, or replacement document."""

    def __init__(self, code: str, detail: str):
        self.code = code
        super().__init__(f"{code}: {detail}")


def validate_evidence_store(store: dict) -> None:
    """Validate the public schema and enforce unique evidence IDs."""
    error = next(_VALIDATOR.iter_errors(store), None)
    if error is not None:
        raise IntakeValidationError("invalid_store", f"{error.json_path}: {error.message}")
    ids = [fact["evidence_id"] for fact in store["evidences"]]
    if len(ids) != len(set(ids)):
        raise IntakeValidationError("duplicate_evidence_id", "evidence IDs must be unique")
    try:
        json.dumps(store, allow_nan=False)
    except (ValueError, TypeError, OverflowError) as exc:
        raise IntakeValidationError("invalid_store", "store must serialize as JSON") from exc

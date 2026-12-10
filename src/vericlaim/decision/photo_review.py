"""Apply an inspection finding to the cited photo check in a new snapshot."""

from vericlaim.evidence_store import validate_evidence_store

from .checks import _derived


DAMAGE_CHECK = "image_damage_consistency"


def pending_damage_check(store):
    return next((fact for fact in store["evidences"]
                 if fact["attributes"].get("kind") == "image_check"
                 and fact["attributes"]["code"] == DAMAGE_CHECK
                 and fact["attributes"]["status"] in ("unmet", "conflicting")), None)


def cited_photo_facts(store, check):
    return [fact for fact in store["evidences"]
            if fact["evidence_id"] in check["attributes"]["citations"]
            and fact["attributes"]["kind"] == "image_damage"
            and fact["attributes"].get("document_version")]


def inspection_evidence(store, check, photo, note, version):
    return _derived(
        store["claim_id"], "photo_inspection", "photo_inspection",
        "Reviewer recorded that an inspection confirmed damage in the declared impact area.",
        {"value": "declared_damage_confirmed", "passage": note, "document_version": version,
         "photo_evidence_id": photo["evidence_id"], "resolves_check_id": check["evidence_id"]},
        source="image", ref="reviewer-inspection.txt#L1",
    )


def apply_inspection(store, finding):
    check = pending_damage_check(store)
    attrs = finding["attributes"]
    if (check is None or check["evidence_id"] != attrs["resolves_check_id"]
            or attrs["photo_evidence_id"] not in {fact["evidence_id"] for fact in cited_photo_facts(store, check)}):
        raise ValueError("The inspection finding does not match the current photo check.")
    updated = _derived(
        store["claim_id"], "image_check", DAMAGE_CHECK,
        "The original photo finding remains on record. The reviewer confirmed the declared damage on inspection.",
        {**check["attributes"], "status": "met", "request": None,
         "citations": [*check["attributes"]["citations"], finding["evidence_id"]]},
        source="image",
    )
    result = {**store, "evidences": [
        *(updated if fact is check else fact for fact in store["evidences"]), finding,
    ]}
    validate_evidence_store(result)
    return result

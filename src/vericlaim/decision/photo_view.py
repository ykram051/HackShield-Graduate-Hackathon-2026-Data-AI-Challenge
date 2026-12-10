"""Escalate when known photo views omit the declared end or side."""

from vericlaim.evidence_store import validate_evidence_store

from .checks import _areas, _derived


_ENDS = {"front", "rear"}
_SIDES = {"left", "right"}


def check_photo_view(store):
    facts = store["evidences"]
    check = next((fact for fact in facts if fact["attributes"].get("kind") == "image_check"
                  and fact["attributes"]["code"] == "image_damage_consistency"), None)
    if check is None or check["attributes"]["status"] != "missing":
        return store
    declared = next((fact for kind in ("incident_impact_location", "incident_description")
                     for fact in facts if fact["attributes"].get("kind") == kind), None)
    directions = _areas(declared["attributes"]["value"]) & (_ENDS | _SIDES)
    if len(directions) != 1:
        return store
    perpendicular = _SIDES if directions <= _ENDS else _ENDS
    photos = [fact for fact in facts if fact["attributes"].get("kind") == "image_file"]
    views = [fact for fact in facts if fact["attributes"].get("kind") == "image_view"]
    photo_refs = {fact["source_ref"] for fact in photos}
    if (not views or {fact["source_ref"].rsplit("#", 1)[0] for fact in views} != photo_refs
            or any(not (areas := _areas(fact["attributes"]["value"]) & (_ENDS | _SIDES))
                   or not areas <= perpendicular
                   for fact in views)
            or any(fact["attributes"].get("kind") == "image_unreadable" for fact in facts)):
        return store
    direction, = directions
    attrs = check["attributes"]
    updated = _derived(
        store["claim_id"], "image_check", attrs["code"],
        f"The submitted views do not show the declared {direction} impact area.",
        {**attrs, "request": f"Provide photos showing the vehicle's {direction} impact area, or verify it on inspection.",
         "citations": list(dict.fromkeys([*attrs["citations"], *(fact["evidence_id"] for fact in [*views, *photos])]))},
        source="image",
    )
    result = {**store, "evidences": [updated if fact is check else fact for fact in facts]}
    validate_evidence_store(result)
    return result

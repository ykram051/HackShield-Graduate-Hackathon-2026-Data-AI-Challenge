"""Request a relevant view when known and unverified images cannot confirm it."""

from vericlaim.evidence_store import validate_evidence_store

from .checks import _areas, _derived
from .photo_view import check_photo_view


def check_unverified_view(store):
    result = check_photo_view(store)
    if result is not store:
        return result
    facts = store["evidences"]
    check = next((fact for fact in facts if fact["attributes"].get("kind") == "image_check"
                  and fact["attributes"]["code"] == "image_damage_consistency"
                  and fact["attributes"]["status"] == "missing"
                  and not fact["attributes"]["request"]), None)
    if check is None:
        return store
    cited = set(check["attributes"]["citations"])
    declared = next((fact for fact in facts if fact["evidence_id"] in cited
                     and fact["attributes"]["kind"] in ("incident_impact_location", "incident_description")), None)
    areas = _areas(declared["attributes"]["value"]) & {"front", "rear", "left", "right"} if declared else set()
    unknown = [fact for fact in facts if fact["attributes"].get("kind") == "image_unanalyzed"]
    if len(areas) != 1 or not unknown:
        return store
    area, = areas
    photos = [fact for fact in facts if fact["attributes"].get("kind") == "image_file"]
    attrs = check["attributes"]
    updated = _derived(
        store["claim_id"], "image_check", attrs["code"],
        f"The available verified views do not cover the declared {area} impact area.",
        {**attrs, "request": f"Provide a view showing the vehicle's {area} impact area, or verify it on inspection.",
         "citations": list(dict.fromkeys([*attrs["citations"], *(fact["evidence_id"] for fact in [*unknown, *photos])]))},
        source="image",
    )
    result = {**store, "evidences": [updated if fact is check else fact for fact in facts]}
    validate_evidence_store(result)
    return result

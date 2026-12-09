import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from vericlaim.intake import IntakeValidationError, build_evidence_store, validate_evidence_store


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "data" / "synthetic-dataset"
CLAIMS = json.loads((FIXTURES / "claims.json").read_text(encoding="utf-8"))
POLICIES = json.loads((FIXTURES / "policies.json").read_text(encoding="utf-8"))
ESTIMATE = FIXTURES.parent / "sample-claim" / "repair-estimate.txt"


def build(index, *, fixture_dir=FIXTURES, refs=None, claim=None):
    if claim is None:
        claim = CLAIMS[index]
    return build_evidence_store(
        claim,
        POLICIES[index],
        claim["attachments"] if refs is None else refs,
        fixture_dir=fixture_dir,
        claim_ref=f"claims.json#/{index}",
        policy_ref=f"policies.json#/{index}",
    )


def by_kind(store, kind):
    return next(fact for fact in store["evidences"] if fact["attributes"]["kind"] == kind)


def value(store, kind):
    return by_kind(store, kind)["attributes"]["value"]


class IntakeTests(unittest.TestCase):
    def test_001_handoff_is_stable_and_matches_export(self):
        store = build(0)
        self.assertEqual(value(store, "estimate_amount"), 1850)
        self.assertEqual(value(store, "estimate_currency"), "EUR")
        self.assertEqual(value(store, "estimate_date"), "2026-11-18")
        self.assertEqual(value(store, "policy_deductible_eur"), 300)
        self.assertEqual(by_kind(store, "estimate_amount")["source_ref"], "../sample-claim/repair-estimate.txt#L5")
        self.assertEqual(by_kind(store, "incident_date")["source_ref"], "claims.json#/0/incident/date")
        self.assertEqual(store, build(0))
        exported = json.loads((FIXTURES / "evidence-store-001.json").read_text(encoding="utf-8"))
        self.assertEqual(store, exported)

    def test_002_missing_estimate(self):
        store = build(1)
        self.assertEqual(store["consistency"], {"status": "ambiguous", "issues": ["estimate_missing"]})
        self.assertEqual(value(store, "form_amount_eur"), 4200)
        self.assertFalse(any(fact["source_type"] == "pdf" for fact in store["evidences"]))
        self.assertEqual(build(1, refs=["absent.txt"])["consistency"]["issues"], ["estimate_missing"])

    def test_003_preserves_both_amounts(self):
        store = build(2)
        self.assertEqual(value(store, "form_amount_eur"), 9800)
        self.assertEqual(value(store, "estimate_amount"), 1850)

    def test_004_preserves_mechanical_failure(self):
        store = build(3)
        self.assertEqual(value(store, "incident_type"), "mechanical_failure")
        self.assertEqual(value(store, "policy_coverage"), "third_party_liability")

    def test_extracts_edited_document(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / ESTIMATE.name
            path.write_text(ESTIMATE.read_text(encoding="utf-8").replace("1850", "1975,25"), encoding="utf-8")
            store = build(0, fixture_dir=path.parent, refs=[path.name])
        self.assertEqual(value(store, "estimate_amount"), 1975.25)
        self.assertEqual(value(store, "form_amount_eur"), 1850)

    def test_unreadable_and_partial_estimates_preserve_usable_facts(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / ESTIMATE.name
            path.write_bytes(b"\xff")
            unreadable = build(0, fixture_dir=path.parent, refs=[path.name])
            path.write_text("Montant total TTC: unknown\nDate du devis: 2026-11-18\n", encoding="utf-8")
            partial = build(0, fixture_dir=path.parent, refs=[path.name])
        self.assertEqual(unreadable["consistency"]["issues"], ["estimate_unreadable"])
        self.assertEqual(value(unreadable, "form_amount_eur"), 1850)
        self.assertEqual(partial["consistency"]["issues"], ["estimate_malformed"])
        self.assertEqual(value(partial, "estimate_date"), "2026-11-18")

    def test_rejects_invalid_input_and_duplicate_evidence_ids(self):
        claim = deepcopy(CLAIMS[0])
        claim["incident"]["date"] = "2026-02-30"
        with self.assertRaisesRegex(IntakeValidationError, "invalid_input"):
            build(0, claim=claim)
        store = build(0)
        store["evidences"].append(store["evidences"][0])
        with self.assertRaisesRegex(IntakeValidationError, "duplicate_evidence_id"):
            validate_evidence_store(store)

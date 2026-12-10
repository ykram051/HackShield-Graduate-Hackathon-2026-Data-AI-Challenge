import io
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from PIL import Image, ImageDraw

from vericlaim.decision.image_evidence import arbitrate_with_image_evidence, enrich_image_checks
from vericlaim.demo import run_demo
from vericlaim.engines import assess, intake, new_history
from vericlaim.intake.archive import DocumentArchive
from vericlaim.intake.images import ImageHistory, add_image_evidence


ROOT = Path(__file__).resolve().parents[1]
POLICY_TEXT = (ROOT / "data/synthetic-dataset/contracts/auto-policy-synthetic.md").read_text(encoding="utf-8")


def photo(path, *, colour="#888888", spot=(300, 200), exif_date=None, fmt="JPEG"):
    image = Image.new("RGB", (640, 400), "#cfe0e8")
    draw = ImageDraw.Draw(image)
    draw.rectangle([120, 120, 520, 330], fill=colour)
    draw.ellipse([spot[0] - 40, spot[1] - 25, spot[0] + 40, spot[1] + 25], fill="#222222")
    exif = Image.Exif()
    if exif_date:
        exif.get_ifd(0x8769)[36867] = exif_date.replace("-", ":") + " 09:00:00"
    buffer = io.BytesIO()
    image.save(buffer, fmt, **({"exif": exif} if fmt == "JPEG" else {}))
    path.write_bytes(buffer.getvalue())
    return path


def annotate(path, view, labels, style="vehide"):
    if style == "via":
        regions = [{"shape_attributes": {"name": "rect", "x": 10, "y": 10, "width": 20, "height": 20},
                    "region_attributes": {"class": label}} for label in labels]
        entry = {"filename": path.name, "view": view, "regions": regions}
    else:
        regions = [{"all_x": [1, 5, 5], "all_y": [1, 1, 5], "class": label} for label in labels]
        entry = {"name": path.name, "view": view, "regions": regions}
    path.with_name(path.name + ".annotations.json").write_text(json.dumps({path.name: entry}), encoding="utf-8")


def claim(claim_id, description, photos, *, date="2026-06-10", amount=1800):
    return ({"claim_id": claim_id, "policy_id": f"P-{claim_id}",
             "incident": {"date": date, "type": "collision", "description": description},
             "estimated_amount_eur": amount, "attachments": ["estimate.txt", *photos]},
            {"policy_id": f"P-{claim_id}", "product": "test", "effective_from": "2026-01-01",
             "effective_to": "2026-12-31", "coverage": ["collision_damage"], "deductible_eur": 300})


class ImageSpecialistTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "estimate.txt").write_text(
            "Montant total TTC: 1800 EUR\nDate du devis: 2026-06-12\nZone: Front bumper repair\n", encoding="utf-8")
        self.archive = DocumentArchive(self.dir / "archive")

    def tearDown(self):
        self.tmp.cleanup()

    def run_claim(self, claim_id, description, photos, history=None, engine="image-evidence-v8", **kwargs):
        record, policy = claim(claim_id, description, photos, **kwargs)
        store = intake(record, policy, record["attachments"], engine=engine, fixture_dir=self.dir,
                       archive=self.archive, history=history if history is not None else new_history(engine))
        return assess(store, POLICY_TEXT, engine=engine)

    def kinds(self, store):
        return {fact["attributes"]["kind"]: fact for fact in store["evidences"] if fact["source_type"] == "image"}

    def test_matching_damage_is_cited_in_automatic_payment(self):
        annotate(photo(self.dir / "front.jpg", exif_date="2026-06-10"), "front", ["mop_lom"])
        store, decision, _ = self.run_claim("A", "Front impact at a junction.", ["front.jpg"])
        facts = self.kinds(store)
        self.assertEqual(facts["image_damage"]["attributes"]["value"], {"visible": True, "types": ["dent"], "regions": 1})
        self.assertEqual(facts["image_capture_date"]["attributes"]["value"], "2026-06-10")
        self.assertEqual((decision["route"], decision["eligible_amount_eur"]), ("automatic", 1500))
        self.assertIn(("image_damage_consistency", "met"), [(r["code"], r["status"]) for r in decision["reasons"]])
        index = {fact["evidence_id"] for fact in store["evidences"]}
        self.assertTrue(set(decision["citations"]) <= index)
        self.assertIn(facts["image_damage"]["evidence_id"], decision["citations"])
        archived, _ = self.archive.reopen(facts["image_file"])
        self.assertEqual(archived, (self.dir / "front.jpg").read_bytes())

    def test_wrong_side_and_intact_photos_go_to_human_review(self):
        annotate(photo(self.dir / "rear.jpg"), "rear", ["mop_lom"])
        _, decision, _ = self.run_claim("B", "Front impact against a post.", ["rear.jpg"])
        self.assertEqual(decision["route"], "human_review")
        annotate(photo(self.dir / "front.jpg", spot=(600, 380)), "front", [])
        _, decision, _ = self.run_claim("C", "Front impact against a post.", ["front.jpg"])
        self.assertEqual((decision["route"], decision["fraud_score"]), ("human_review", 0))

    def test_reuse_and_predated_capture_are_fraud_signals_not_declines(self):
        history = new_history("image-evidence-v8")
        annotate(photo(self.dir / "a.jpg"), "front", ["mop_lom"])
        self.run_claim("D1", "Front impact.", ["a.jpg"], history=history)
        original = Image.open(self.dir / "a.jpg")
        original.resize((448, 280)).save(self.dir / "b.jpg", quality=70)
        annotate(self.dir / "b.jpg", "front", ["mop_lom"])
        _, decision, _ = self.run_claim("D2", "Front impact.", ["b.jpg"], history=history)
        self.assertEqual((decision["decision"], decision["route"]), ("undetermined", "fraud_review"))
        self.assertIn("image_reuse", decision["fraud_signals"])
        annotate(photo(self.dir / "old.jpg", colour="#334455", exif_date="2026-03-01"), "front", ["mop_lom"])
        _, decision, _ = self.run_claim("D3", "Front impact.", ["old.jpg"], history=history)
        self.assertEqual(decision["route"], "fraud_review")
        self.assertEqual(decision["fraud_signals"], ["image_capture_date"])
        self.assertAlmostEqual(decision["fraud_score"], 0.5)

    def test_v8_does_not_flag_a_different_photo_of_the_same_template(self):
        history = new_history("image-evidence-v8")
        annotate(photo(self.dir / "a.jpg", colour="#888888"), "front", ["mop_lom"])
        self.run_claim("E1", "Front impact.", ["a.jpg"], history=history)
        annotate(photo(self.dir / "c.jpg", colour="#8a3030", spot=(380, 230)), "front", ["mop_lom"])
        _, decision, _ = self.run_claim("E2", "Front impact.", ["c.jpg"], history=history)
        self.assertEqual(decision["route"], "automatic")

    def test_unreadable_and_unanalyzable_photos_are_explicit(self):
        (self.dir / "broken.jpg").write_bytes(b"\xff\xd8 not a jpeg")
        store, decision, _ = self.run_claim("F", "Front impact.", ["broken.jpg", "missing.png"])
        values = sorted(f["attributes"]["value"] for f in store["evidences"] if f["attributes"]["kind"] == "image_unreadable")
        self.assertEqual(values, ["missing", "undecodable"])
        self.assertEqual(decision["route"], "human_review")
        photo(self.dir / "plain.png", fmt="PNG")
        annotate(photo(self.dir / "odd.jpg"), "front", ["not_a_class"])
        store, decision, _ = self.run_claim("G", "Front impact.", ["plain.png", "odd.jpg"])
        unanalyzed = [f["attributes"] for f in store["evidences"] if f["attributes"]["kind"] == "image_unanalyzed"]
        self.assertEqual(sorted(item["value"] for item in unanalyzed), ["analyzer_error", "no_analyzer"])
        self.assertEqual(decision["route"], "automatic")

    def test_via_format_is_read(self):
        annotate(photo(self.dir / "v.jpg"), "front", ["tray_son", "be_den"], style="via")
        store, _, _ = self.run_claim("H", "Front impact.", ["v.jpg"])
        self.assertEqual(self.kinds(store)["image_damage"]["attributes"]["value"]["types"], ["broken_lamp", "scratch"])

    def test_arbiter_rejects_forged_image_citations(self):
        annotate(photo(self.dir / "front.jpg"), "front", ["mop_lom"])
        store, _, _ = self.run_claim("I", "Front impact.", ["front.jpg"])
        forged = deepcopy(store)
        check = next(f for f in forged["evidences"] if f["attributes"]["kind"] == "image_check")
        check["attributes"]["citations"].append("ev-invented-0000")
        with self.assertRaisesRegex(ValueError, "citation_invalid"):
            arbitrate_with_image_evidence(forged)
        with self.assertRaises(ValueError):
            enrich_image_checks(store, POLICY_TEXT)

    def test_supplied_cases_with_photo_engine(self):
        with tempfile.TemporaryDirectory() as output:
            cases = run_demo(Path(output), "image-evidence-v8")
        first = {claim_id: history[0]["decision"] for claim_id, history in cases.items()}
        self.assertEqual((first["CLM-SYN-001"]["route"], first["CLM-SYN-001"]["eligible_amount_eur"]), ("automatic", 1550))
        self.assertEqual(first["CLM-SYN-002"]["route"], "human_review")
        self.assertEqual(first["CLM-SYN-003"]["route"], "fraud_review")
        self.assertIn("image_reuse", first["CLM-SYN-003"]["fraud_signals"])
        self.assertEqual((first["CLM-SYN-004"]["decision"], first["CLM-SYN-004"]["route"]), ("not_covered", "automatic"))
        self.assertTrue(all(h["engine"]["name"] == "image-evidence-v8" for history in cases.values() for h in history))

    def test_history_only_flags_earlier_claims(self):
        history = ImageHistory()
        annotate(photo(self.dir / "a.jpg"), "front", ["mop_lom"])
        record, policy = claim("J1", "Front impact.", ["a.jpg", "a.jpg"])
        store = intake(record, policy, record["attachments"], engine="image-evidence-v7", fixture_dir=self.dir,
                       archive=self.archive, history=history)
        self.assertFalse([f for f in store["evidences"] if f["attributes"]["kind"] == "image_prior_use"])
        self.assertEqual(sum(f["attributes"]["kind"] == "image_file" for f in store["evidences"]), 1)
        with self.assertRaises(ValueError):
            add_image_evidence(store, ["a.jpg"], fixture_dir=self.dir)


if __name__ == "__main__":
    unittest.main()

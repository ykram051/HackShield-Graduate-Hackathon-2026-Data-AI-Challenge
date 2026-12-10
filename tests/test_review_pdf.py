import json
import re
import unittest
from concurrent.futures import Future
from html import unescape
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from urllib.parse import urlencode
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from pypdf import PdfReader, PdfWriter

from vericlaim.decision.arbiter import arbitrate
from vericlaim.decision.checks import enrich_evidence_store
from vericlaim.decision.image_evidence import arbitrate_with_image_evidence
from vericlaim.demo import FIXTURES
from vericlaim.evaluation import run_contrasts, score_ocr_pages, write_synthetic_pdf
from vericlaim.intake import build_evidence_store
from vericlaim.intake.archive import DocumentArchive
from vericlaim.review import ReviewSession
from vericlaim.review_screen import serve_review


TRUTH = {"estimate_date": "2026-11-21", "estimate_amount": 4200, "estimate_currency": "EUR"}
CASE_002 = "CLM-SYN-002"
CASE_003 = "CLM-SYN-003"


class ReviewPdfTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "estimate.pdf"
        self.session = ReviewSession(self.root / "review")

    def test_pdf_upload_keeps_version_and_page_passage(self):
        write_synthetic_pdf(self.path, TRUTH)
        writer = PdfWriter()
        writer.add_blank_page(width=600, height=420)
        writer.add_page(PdfReader(BytesIO(self.path.read_bytes())).pages[0])
        writer.write(self.path)
        self.session.upload_bytes(CASE_002, self.path.name, self.path.read_bytes())
        self.session.grade(CASE_002, 1, "agree", "Appropriate request for an estimate.")
        self.session.grade(CASE_002, 2, "uncertain")
        original, new = ReviewSession(self.session.root).history(CASE_002)
        self.assertEqual(original["decision"]["route"], "human_review")
        self.assertEqual(new["decision"]["eligible_amount_eur"], 3700)
        self.assertEqual((original["grade"]["value"], new["grade"]["value"]), ("agree", "uncertain"))
        for kind, passage in (("estimate_date", "Date du devis: 2026-11-21"),
                              ("estimate_amount", "Montant total TTC: 4200 EUR")):
            fact = next(f for f in new["evidence_store"]["evidences"] if f["attributes"]["kind"] == kind)
            self.assertEqual(fact["attributes"]["page"], 2)
            self.assertEqual(fact["attributes"]["passage"], passage)
            _, raw, locator = self.session.reopen(CASE_002, 2, fact["evidence_id"])
            self.assertEqual(raw, self.path.read_bytes())
            self.assertTrue(locator.startswith("page=2&line="))

    def test_initial_scan_routes_to_review_and_scan_upload_keeps_history(self):
        write_synthetic_pdf(self.path, TRUTH, scan=True)
        raw = self.path.read_bytes()
        archive = DocumentArchive(self.root / "scan-archive")
        claim = self.session.cases[CASE_002]["claim"]
        policies = json.loads((FIXTURES / "policies.json").read_text())
        store = build_evidence_store(claim, policies[1], [self.path.name], fixture_dir=self.root, archive=archive)
        self.assertEqual(store["consistency"]["issues"], ["estimate_scan_only"])
        self.assertFalse(any(f["attributes"]["kind"] == "estimate_amount" for f in store["evidences"]))
        page = next(f for f in store["evidences"] if f["attributes"]["kind"] == "estimate_document_status")
        self.assertEqual(archive.reopen(page), (raw, "page=1"))
        result = arbitrate(enrich_evidence_store(store, self.session.policy))
        self.assertEqual(result["route"], "human_review")
        self.assertIn("selectable text", result["review_requests"][0]["message"])
        self.assertIn(page["evidence_id"], result["review_requests"][0]["citations"])
        with self.assertRaisesRegex(ValueError, "image-only page"):
            self.session.upload_bytes(CASE_002, self.path.name, raw)
        self.assertEqual(len(ReviewSession(self.session.root).history(CASE_002)), 1)

    def test_review_http_actions(self):
        ready = Future()
        thread = Thread(target=serve_review, args=(self.session.root, 0),
                        kwargs={"ready": ready.set_result, "scan_engine": "windows"}, daemon=True)
        thread.start()
        server = ready.result(timeout=5)
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"

        def get(path):
            with urlopen(base + path, timeout=5) as response:
                return response.read().decode()

        def post(fields):
            request = Request(base + "/action", data=urlencode(fields).encode())
            with urlopen(request, timeout=5) as response:
                return response.read().decode()

        page = get("/")
        self.assertIn("Decision lab", page)
        for change, expected in (
            ("date", ("Fraud review", "estimate date 2026-11-19 precedes", "No payout")),
            ("amount", ("payout increased by €0.01", "rounding tolerance", "€1,550.01")),
            ("deductible", ("payout decreased by €150.00", "policy deductible eur: 450", "€1,400.00")),
        ):
            with self.subTest(experiment=change):
                lab = get(f"/lab?change={change}")
                for text in expected:
                    self.assertIn(text, lab)
        self.assertEqual(len(ReviewSession(self.session.root).history(CASE_002)), 1)
        token = re.search(r'name="token" value="([^"]+)"', page)[1]
        data = (FIXTURES / "uploads" / "repair-estimate-002.pdf").read_bytes()
        boundary = "review-test-boundary"
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
            for key, value in {"action": "upload", "case": CASE_002, "token": token}.items()
        ]
        parts += [f'--{boundary}\r\nContent-Disposition: form-data; name="estimate"; filename="estimate.pdf"\r\nContent-Type: application/pdf\r\n\r\n'.encode(),
                  data, f'\r\n--{boundary}--\r\n'.encode()]
        upload = Request(base + "/action", data=b"".join(parts),
                         headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        with urlopen(upload, timeout=5) as response:
            updated = response.read().decode()
        self.assertIn("Previous decision", updated)
        self.assertIn("€3,700.00", updated)
        source = unescape(re.search(r'href="(/source\?[^"]+#page=1)"', updated)[1])
        with urlopen(base + source, timeout=5) as response:
            self.assertEqual(response.headers.get_content_type(), "application/pdf")
            self.assertEqual(response.read(), data)
        updated = post({"action": "grade", "case": CASE_002, "token": token, "snapshot": 1, "grade": "agree"})
        self.assertIn("<option selected>agree</option>", updated)
        page = get(f"/?case={CASE_003}")
        estimate = re.search(r'name="estimate" value="([^"]+)"', page)[1]
        self.assertIn("2026-11-25", page)
        self.assertIn("2026-11-18", page)
        self.assertIn("Provisional", page)
        updated = post({"action": "earlier", "case": CASE_003, "token": token, "estimate": estimate})
        self.assertIn("amount is no longer compared", updated)
        self.assertIn("Provide a repair estimate for the current accident.", updated)
        self.assertEqual(ReviewSession(self.session.root).history(CASE_003)[-1]["decision"]["discrepancies"], [])

        scan = self.root / "scan.pdf"
        write_synthetic_pdf(scan, TRUTH, scan=True)
        parts[-2] = scan.read_bytes()
        scan_request = Request(base + "/action", data=b"".join(parts),
                               headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        recognized = [{"page": 1, "passages": ["Montant total TTC: 4208 EUR", "Date du devis: 2026-11-21"]}]
        with patch("vericlaim.review.ocr_backend", return_value=lambda path: recognized):
            with urlopen(scan_request, timeout=5) as response:
                pending = response.read().decode()
        self.assertIn("Confirm scan fields", pending)
        self.assertIn("4208 EUR", pending)
        confirmed = post({
            "action": "confirm", "case": CASE_002, "token": token, "snapshot": 3,
            **TRUTH,
            **{f"{kind}_page": 1 for kind in (*TRUTH, "estimate_damage_area")},
        })
        self.assertIn("€3,700.00", confirmed)
        self.assertEqual(ReviewSession(self.session.root).history(CASE_002)[-1]["ocr_review_of"], 3)

    def test_contrast_protocol_and_ocr_scoring_stay_separate(self):
        report = run_contrasts(self.root / "eval", repeats=1)
        self.assertEqual(report["overall"]["joint_outcome_agreement"],
                         sum(row["expected"] == row["observed"] for row in report["cases"]))
        self.assertEqual(report["reserved"]["field_exact_matches"], 12)
        cent = next(row for row in report["cases"] if row["pair"] == "cent-boundary" and row["side"] == "after")
        self.assertEqual(cent["expected"], ["covered", "automatic", 1550.01])
        sample = [{"page": 1, "passages": ["Date du devis: 2026-11-21", "Montant total TTC: 420O EUR"]}]
        self.assertEqual(score_ocr_pages(sample, self.path, TRUTH)["exact_matches"], 1)

    def test_v8_review_replays_estimate_and_cited_photo_inspection_independently(self):
        engine = "image-evidence-v8"
        root = self.root / "v8"
        session = ReviewSession(root, engine)
        initial = session.history(CASE_002)[0]
        self.assertIn("Provide a readable repair estimate", str(initial["decision"]["review_requests"]))
        self.assertIn("image_damage_consistency", str(initial["decision"]["review_requests"]))
        write_synthetic_pdf(self.path, TRUTH, scan=True)
        session.upload_bytes(CASE_002, self.path.name, self.path.read_bytes(), scan_engine="windows",
                             ocr_lines=lambda _: [])
        with self.assertRaisesRegex(ValueError, "different engine"):
            ReviewSession(root)

        ready = Future()
        thread = Thread(target=serve_review, args=(root, 0),
                        kwargs={"ready": ready.set_result, "engine": engine}, daemon=True)
        thread.start()
        server = ready.result(timeout=5)
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"
        with urlopen(base, timeout=5) as response:
            token = re.search(r'name="token" value="([^"]+)"', response.read().decode())[1]

        def post(action, snapshot, **fields):
            data = urlencode({"token": token, "case": CASE_002, "action": action,
                              "snapshot": snapshot, **fields}).encode()
            with urlopen(Request(base + "/action", data=data), timeout=5) as response:
                return response.read().decode()

        page = post("confirm", 2, **TRUTH, **{f"{kind}_page": 1 for kind in (*TRUTH, "estimate_damage_area")})
        self.assertIn("Review the photo finding", page)
        confirmed = ReviewSession(root, engine).history(CASE_002)[-1]
        self.assertEqual(confirmed["decision"]["route"], "human_review")
        self.assertIsNone(confirmed["decision"]["eligible_amount_eur"])
        self.assertEqual([item["checks"] for item in confirmed["decision"]["review_requests"]],
                         [["image_damage_consistency"]])
        self.assertIn("review_requests", confirmed["changes"]["outcome"])
        photo = re.search(r'<select name="photo" required><option value="([^"]+)"', page)[1]
        source = unescape(re.search(r'<img alt="Photo cited by the damage finding" src="([^"]+)"', page)[1])
        with urlopen(base + source, timeout=5) as response:
            self.assertEqual(response.headers.get_content_type(), "image/svg+xml")
            original_image = response.read()

        note = "Synthetic inspection confirmed damage on the front bumper."
        for snapshot, citation in ((2, photo), (3, "missing")):
            with self.assertRaises(HTTPError) as rejected:
                post("confirm-photo", snapshot, photo=citation, note=note)
            self.assertEqual(rejected.exception.code, 400)
        self.assertEqual(len(ReviewSession(root, engine).history(CASE_002)), 3)

        page = post("confirm-photo", 3, photo=photo, note=note)
        self.assertIn("€3,700.00", page)
        self.assertIn("Previous decision", page)
        reopened = ReviewSession(root, engine)
        final = reopened.history(CASE_002)[-1]
        self.assertEqual(final["decision"]["engine"], engine)
        self.assertEqual(final["decision"]["route"], "automatic")
        self.assertEqual(final["decision"]["eligible_amount_eur"], 3700)
        self.assertEqual(final["decision"]["review_requests"], [])
        self.assertEqual(final["changes"]["outcome"]["route"], {"before": "human_review", "after": "automatic"})
        facts = {fact["attributes"]["kind"]: fact for fact in final["evidence_store"]["evidences"]}
        finding = facts["photo_inspection"]
        self.assertIn(finding["evidence_id"], final["decision"]["citations"])
        self.assertIn(photo, final["decision"]["citations"])
        self.assertEqual(finding["attributes"]["photo_evidence_id"], photo)
        self.assertEqual(reopened.reopen(CASE_002, 4, finding["evidence_id"])[1], note.encode())
        self.assertEqual(reopened.reopen(CASE_002, 4, photo)[1], original_image)
        self.assertEqual(reopened.history(CASE_002)[2], confirmed)
        with patch.object(DocumentArchive, "reopen", side_effect=OSError("archive offline")):
            self.assertEqual(arbitrate_with_image_evidence(final["evidence_store"])["eligible_amount_eur"], 3700)

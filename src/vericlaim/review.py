import argparse
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from vericlaim.decision.image_evidence import arbitrate_with_image_evidence
from vericlaim.decision.photo_review import apply_inspection, cited_photo_facts, inspection_evidence, pending_damage_check
from vericlaim.decision.replay import compare_assessments
from vericlaim.demo import FIXTURES, load_intake_cases
from vericlaim.engines import assess, engine_version, new_history
from vericlaim.intake import IntakeValidationError, replace_estimate
from vericlaim.intake.archive import DocumentArchive
from vericlaim.intake.evidence import confirm_scan, extract_estimate_fields
from vericlaim.intake.ocr import ocr_backend


GRADES = ("agree", "disagree", "uncertain")
REVIEW_CASES = ("CLM-SYN-002", "CLM-SYN-003")
DEFAULT_OUTPUT = Path("data/raw/vericlaim-review")
OCR_FIELDS = ("estimate_date", "estimate_amount", "estimate_currency", "estimate_damage_area")
REVIEW_ENGINES = ("base", "image-evidence-v8")


class ReviewSession:
    """Persist a single local reviewer's history and grades."""

    def __init__(self, root, engine="base"):
        if engine not in REVIEW_ENGINES:
            raise ValueError("Unknown reviewer engine.")
        self.engine = engine
        self.root = Path(root)
        self.archive = DocumentArchive(self.root / "documents")
        self.path = self.root / "review.json"
        policy = FIXTURES / "contracts" / "auto-policy-synthetic.md"
        raw = policy.read_bytes()
        self.policy = raw.decode("utf-8")
        self.clause_version = self.archive.save(raw)
        self._loaded_state = self._read_state()
        if self._loaded_state is not None:
            self.cases = self._decode_state(self._loaded_state)
            if any(entry["decision"].get("engine", "base") != engine
                   for case_id in REVIEW_CASES for entry in self.cases[case_id]["history"]):
                raise ValueError("This review history uses a different engine. Choose a fresh output directory.")
        else:
            self.cases = {
                claim["claim_id"]: {"claim": claim, "history": [self._assess(intake)]}
                for claim, intake in load_intake_cases(FIXTURES, self.archive, engine, new_history(engine))
                if claim["claim_id"] in REVIEW_CASES
            }
            self._save()

    def _read_state(self):
        try:
            return self.path.read_bytes()
        except FileNotFoundError:
            return None

    @staticmethod
    def _decode_state(raw):
        try:
            cases = json.loads(raw)
        except ValueError as exc:
            raise ValueError("Local review history is unreadable.") from exc
        if not isinstance(cases, dict) or any(
            not isinstance(cases.get(case_id), dict)
            or not isinstance(cases[case_id].get("history"), list)
            or not cases[case_id]["history"]
            or not isinstance(cases[case_id].get("claim"), dict)
            or cases[case_id]["claim"].get("claim_id") != case_id
            for case_id in REVIEW_CASES
        ):
            raise ValueError("Local review history has an invalid structure.")
        return cases

    def _save(self):
        try:
            with closing(sqlite3.connect(self.root / ".review-write.sqlite", timeout=5)) as lock:
                lock.execute("BEGIN IMMEDIATE")
                latest = self._read_state()
                if latest != self._loaded_state:
                    if latest is not None:
                        self._decode_state(latest)
                        self._loaded_state = latest
                    raise ValueError("Review changed in another session. Reload and retry your action.")
                updated = json.dumps(self.cases, indent=2).encode("utf-8")
                self._write_state(updated)
                self._loaded_state = updated
        except (OSError, ValueError, sqlite3.Error) as exc:
            if self._loaded_state is not None:
                self.cases = self._decode_state(self._loaded_state)
            if isinstance(exc, sqlite3.Error):
                raise OSError("Could not lock review state; retry the action.") from exc
            raise

    def _write_state(self, data):
        with NamedTemporaryFile(dir=self.root, delete=False) as stream:
            path = Path(stream.name)
            try:
                stream.write(data)
                stream.close()
                os.replace(path, self.path)
            finally:
                path.unlink(missing_ok=True)

    def _assess(self, intake, previous=None, *, inspection=None, **finding):
        if self.engine == "image-evidence-v8":
            from vericlaim.intake.exact_cent_estimate import recover_exact_cent_fields

            intake = recover_exact_cent_fields(intake, self.archive)
        store, decision, _ = assess(intake, self.policy, engine=self.engine, clause_version=self.clause_version, **finding)
        if inspection is None and previous:
            inspection = next((fact for fact in previous["evidence_store"]["evidences"]
                               if fact["attributes"]["kind"] == "photo_inspection"), None)
        if inspection is not None:
            store = apply_inspection(store, inspection)
            decision = {**arbitrate_with_image_evidence(store), "engine": self.engine}
        entry = {
            "engine": engine_version(self.engine), "intake": intake, "evidence_store": store, "decision": decision,
            "grade": None, "changes": compare_assessments(previous["evidence_store"], store,
                                                           decisions=(previous["decision"], decision)) if previous else None,
        }
        return entry

    def history(self, case_id):
        if case_id not in self.cases:
            raise ValueError("choose case 002 or 003")
        return self.cases[case_id]["history"]

    def upload_bytes(self, case_id, filename, raw, *, scan_engine=None, ocr_lines=None):
        history = self.history(case_id)
        current = history[-1]
        filename = Path(filename.replace("\\", "/")).name
        if Path(filename).suffix.lower() not in (".txt", ".pdf"):
            raise ValueError("upload a .txt or .pdf repair estimate")
        with TemporaryDirectory(dir=self.root) as temp:
            target = Path(temp) / filename
            target.write_bytes(raw)
            try:
                intake = replace_estimate(
                    self.cases[case_id]["claim"], filename, current["intake"], fixture_dir=temp, archive=self.archive,
                    allow_scan=scan_engine is not None,
                )
            except IntakeValidationError as exc:
                if exc.code == "estimate_scan_only":
                    raise ValueError("Provide a readable repair estimate with selectable text; this PDF contains an image-only page.") from exc
                raise
            candidate = None
            if "estimate_ocr_unconfirmed" in intake["consistency"]["issues"]:
                candidate = {"engine": scan_engine, "pages": [], "proposals": {}, "error": None}
                try:
                    reader = ocr_lines or ocr_backend(scan_engine)
                    candidate["pages"].extend(reader(target))
                except Exception as exc:
                    candidate["error"] = f"OCR unavailable ({type(exc).__name__}). Review the archived scan and enter the fields."
                lines = [(page["page"], n, passage) for page in candidate["pages"]
                         for n, passage in enumerate(page["passages"], 1)]
                candidate["proposals"] = {
                    kind: {"value": value, **location}
                    for _, kind, value, location in extract_estimate_fields(lines, filename)
                }
        entry = self._assess(intake, current)
        if candidate is not None:
            entry["ocr"] = candidate
        history.append(entry)
        self._save()

    def confirm_ocr(self, case_id, snapshot, submitted, pages):
        history = self.history(case_id)
        current = history[-1]
        if snapshot != len(history) or "ocr" not in current:
            raise ValueError("select the current pending scan")
        scan = next(fact for fact in current["intake"]["evidences"]
                    if fact["attributes"]["kind"] == "estimate_document_status")
        self.archive.reopen(scan)
        updated = confirm_scan(current["intake"], submitted, pages, current["ocr"]["proposals"])
        entry = self._assess(updated, current)
        entry["ocr_review_of"] = snapshot
        history.append(entry)
        self._save()

    def record_earlier_incident(self, case_id, estimate_id):
        history = self.history(case_id)
        current = history[-1]
        if any(fact["attributes"]["kind"] == "reviewer_finding" for fact in current["evidence_store"]["evidences"]):
            raise ValueError("this estimate already has a reviewer finding")
        history.append(self._assess(current["intake"], current, earlier_estimate_id=estimate_id))
        self._save()

    def confirm_photo_inspection(self, case_id, snapshot, photo_id, note):
        history = self.history(case_id)
        if self.engine != "image-evidence-v8" or case_id != "CLM-SYN-002" or snapshot != len(history):
            raise ValueError("Select the current v8 snapshot for case 002.")
        current = history[-1]
        store = current["evidence_store"]
        check = pending_damage_check(store)
        if (check is None or not any("image_damage_consistency" in request["checks"]
                                     for request in current["decision"]["review_requests"])):
            raise ValueError("There is no active photo damage finding to resolve.")
        photo = next((fact for fact in cited_photo_facts(store, check) if fact["evidence_id"] == photo_id), None)
        note = " ".join(note.split())
        if photo is None or not 1 <= len(note) <= 500:
            raise ValueError("Cite a photo from the active finding and enter an inspection note of up to 500 characters.")
        self.archive.reopen(photo)
        version = self.archive.save(note.encode("utf-8"))
        finding = inspection_evidence(store, check, photo, note, version)
        history.append(self._assess(current["intake"], current, inspection=finding))
        self._save()

    def grade(self, case_id, snapshot, grade, note=""):
        history = self.history(case_id)
        if grade not in GRADES or not 1 <= snapshot <= len(history):
            raise ValueError("choose an existing snapshot and a valid grade")
        history[snapshot - 1]["grade"] = {"value": grade, "note": note}
        self._save()

    def reopen(self, case_id, snapshot, evidence_id):
        history = self.history(case_id)
        if not 1 <= snapshot <= len(history):
            raise ValueError("snapshot does not exist")
        for fact in history[snapshot - 1]["evidence_store"]["evidences"]:
            if fact["evidence_id"] == evidence_id:
                return fact, *self.archive.reopen(fact)
        raise ValueError("evidence does not exist in this snapshot")


def main():
    parser = argparse.ArgumentParser(description="Review synthetic claim snapshots.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--engine", choices=REVIEW_ENGINES, default="base")
    parser.add_argument("--ocr-engine", choices=("windows", "paddle"), default="windows" if os.name == "nt" else "paddle")
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("show", "upload", "record-earlier", "grade", "confirm-ocr"):
        command = commands.add_parser(action)
        command.add_argument("case", choices=("002", "003"))
        if action == "upload":
            command.add_argument("estimate", type=Path)
        elif action == "record-earlier":
            command.add_argument("--estimate-id", help="Use the currently displayed estimate date by default.")
        elif action == "grade":
            command.add_argument("snapshot", type=int)
            command.add_argument("grade", choices=GRADES)
            command.add_argument("--note", default="")
        elif action == "confirm-ocr":
            command.add_argument("snapshot", type=int)
            command.add_argument("date")
            command.add_argument("amount")
            command.add_argument("currency")
            command.add_argument("--page", type=int, default=1)
            command.add_argument("--damage-area", default="")
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--evaluation-output", type=Path, help="Directory containing the paired holdout reports.")
    serve.add_argument("--candidate-output", type=Path, help="Directory containing the paired candidate holdout reports.")
    serve.add_argument("--coverage-output", type=Path, help="Directory containing the paired clear-decline reports.")
    serve.add_argument("--fresh-baseline-output", type=Path, help="Directory containing paired baseline reports on the fresh holdout.")
    serve.add_argument("--fresh-candidate-output", type=Path, help="Directory containing paired improved reports on the fresh holdout.")
    serve.add_argument("--guarded-output", type=Path, help="Directory containing paired review-safeguard reports.")
    serve.add_argument("--exact-cents-output", type=Path, help="Directory containing paired exact-cent reports.")
    serve.add_argument("--unseen-baseline-output", type=Path, help="Directory containing baseline reports on the unseen suite.")
    serve.add_argument("--unseen-candidate-output", type=Path, help="Directory containing candidate reports on the unseen suite.")
    args = parser.parse_args()
    if args.command == "serve":
        from vericlaim.review_screen import serve_review
        serve_review(args.output, args.port, scan_engine=args.ocr_engine, engine=args.engine,
                     evaluation_output=args.evaluation_output, candidate_output=args.candidate_output,
                     coverage_output=args.coverage_output, fresh_baseline_output=args.fresh_baseline_output,
                     fresh_candidate_output=args.fresh_candidate_output, guarded_output=args.guarded_output,
                     exact_cents_output=args.exact_cents_output,
                     unseen_baseline_output=args.unseen_baseline_output, unseen_candidate_output=args.unseen_candidate_output)
        return
    case_id = f"CLM-SYN-{args.case}"
    try:
        session = ReviewSession(args.output, args.engine)
        if args.command == "upload":
            session.upload_bytes(case_id, args.estimate.name, args.estimate.read_bytes(), scan_engine=args.ocr_engine)
        elif args.command == "record-earlier":
            current = session.history(case_id)[-1]["intake"]["evidences"]
            estimate_id = args.estimate_id or next(
                (fact["evidence_id"] for fact in current if fact["attributes"]["kind"] == "estimate_date"), None,
            )
            if estimate_id is None:
                raise ValueError("there is no dated estimate to link")
            session.record_earlier_incident(case_id, estimate_id)
        elif args.command == "grade":
            session.grade(case_id, args.snapshot, args.grade, args.note)
        elif args.command == "confirm-ocr":
            values = dict(zip(OCR_FIELDS, (args.date, args.amount, args.currency, args.damage_area)))
            session.confirm_ocr(case_id, args.snapshot, values, dict.fromkeys(OCR_FIELDS, args.page))
    except (ValueError, OSError) as exc:
        parser.exit(2, f"{exc}\n")
    print(json.dumps([
        {"snapshot": i, "decision": item["decision"], "grade": item["grade"], "changes": item["changes"],
         "ocr": item.get("ocr"), "ocr_review_of": item.get("ocr_review_of")}
        for i, item in enumerate(session.history(case_id), 1)
    ], indent=2))


if __name__ == "__main__":
    main()

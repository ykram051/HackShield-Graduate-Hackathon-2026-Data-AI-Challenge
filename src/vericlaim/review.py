import argparse
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from vericlaim.decision.arbiter import arbitrate
from vericlaim.decision.checks import enrich_evidence_store
from vericlaim.decision.replay import compare_assessments
from vericlaim.demo import FIXTURES, load_intake_cases
from vericlaim.intake import IntakeValidationError, replace_estimate
from vericlaim.intake.archive import DocumentArchive


GRADES = ("agree", "disagree", "uncertain")
REVIEW_CASES = ("CLM-SYN-002", "CLM-SYN-003")
DEFAULT_OUTPUT = Path("data/raw/vericlaim-review")


class ReviewSession:
    """Persist a single local reviewer's history and grades."""

    def __init__(self, root):
        self.root = Path(root)
        self.archive = DocumentArchive(self.root / "documents")
        self.path = self.root / "review.json"
        policy = FIXTURES / "contracts" / "auto-policy-synthetic.md"
        raw = policy.read_bytes()
        self.policy = raw.decode("utf-8")
        self.clause_version = self.archive.save(raw)
        if self.path.exists():
            self.cases = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            self.cases = {
                claim["claim_id"]: {"claim": claim, "history": [self._assess(intake)]}
                for claim, intake in load_intake_cases(FIXTURES, self.archive)
                if claim["claim_id"] in REVIEW_CASES
            }
            self._save()

    def _save(self):
        with NamedTemporaryFile(dir=self.root, delete=False) as stream:
            path = Path(stream.name)
            try:
                stream.write(json.dumps(self.cases, indent=2).encode("utf-8"))
                stream.close()
                os.replace(path, self.path)
            finally:
                path.unlink(missing_ok=True)

    def _assess(self, intake, previous=None, **finding):
        store = enrich_evidence_store(intake, self.policy, clause_version=self.clause_version, **finding)
        entry = {
            "intake": intake, "evidence_store": store, "decision": arbitrate(store),
            "grade": None, "changes": compare_assessments(previous, store) if previous else None,
        }
        return entry

    def history(self, case_id):
        if case_id not in self.cases:
            raise ValueError("choose case 002 or 003")
        return self.cases[case_id]["history"]

    def upload_bytes(self, case_id, filename, raw):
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
                )
            except IntakeValidationError as exc:
                if exc.code == "estimate_scan_only":
                    raise ValueError("Provide a readable repair estimate with selectable text; this PDF contains an image-only page.") from exc
                raise
        history.append(self._assess(intake, current["evidence_store"]))
        self._save()

    def record_earlier_incident(self, case_id, estimate_id):
        history = self.history(case_id)
        current = history[-1]
        if any(fact["attributes"]["kind"] == "reviewer_finding" for fact in current["evidence_store"]["evidences"]):
            raise ValueError("this estimate already has a reviewer finding")
        history.append(self._assess(current["intake"], current["evidence_store"], earlier_estimate_id=estimate_id))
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
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("show", "upload", "record-earlier", "grade"):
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
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.command == "serve":
        from vericlaim.review_screen import serve_review
        serve_review(args.output, args.port)
        return
    session = ReviewSession(args.output)
    case_id = f"CLM-SYN-{args.case}"
    try:
        if args.command == "upload":
            session.upload_bytes(case_id, args.estimate.name, args.estimate.read_bytes())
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
    except (ValueError, OSError) as exc:
        parser.exit(2, f"{exc}\n")
    print(json.dumps([
        {"snapshot": i, "decision": item["decision"], "grade": item["grade"], "changes": item["changes"]}
        for i, item in enumerate(session.history(case_id), 1)
    ], indent=2))


if __name__ == "__main__":
    main()

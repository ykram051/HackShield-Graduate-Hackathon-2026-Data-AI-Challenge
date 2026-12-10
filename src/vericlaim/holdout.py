"""Evaluate the locked synthetic holdout without supplying labels to the pipeline."""

import argparse
import json
import math
import os
from collections import Counter
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from statistics import mean
from tempfile import NamedTemporaryFile
from threading import Lock
from time import perf_counter
from uuid import uuid4

from vericlaim.decision.arbiter import arbitrate
from vericlaim.decision.checks import enrich_evidence_store
from vericlaim.demo import FIXTURES
from vericlaim.evidence_store import IntakeValidationError
from vericlaim.intake import build_evidence_store
from vericlaim.intake.archive import DocumentArchive
from vericlaim.orchestration import RetryableWorkerError, run_jobs


ROOT = FIXTURES.parents[1]
SUITE = ROOT / "data" / "synthetic-holdout"
FRESH_SUITE = ROOT / "data" / "synthetic-holdout-fresh"
UNSEEN_SUITE = ROOT / "data" / "synthetic-holdout-unseen"
NARRATIVE_SUITE = ROOT / "data" / "synthetic-holdout-narratives"
CLAUSES = FIXTURES / "contracts" / "auto-policy-synthetic.md"
FIELDS = ("estimate_date", "estimate_amount", "estimate_currency")
OUTCOMES = ("decision", "route", "payout", "error")
STAGES = ("intake", "checks", "arbiter")
PARSERS = ("frozen", "locale-v2", "locale-v3")
COMPETING_COVERAGE_RULE = "competing-coverage-v5"
COMPETING_COVERAGE_PATH = "src/vericlaim/decision/competing_coverage_facts.py"
NARRATIVE_REVIEW_RULE = "narrative-review-v6"
NARRATIVE_REVIEW_PATH = "src/vericlaim/decision/narrative_review.py"
COVERAGE_RULES = ("frozen", "clear-exclusion-v3", "guarded-exclusion-v4", COMPETING_COVERAGE_RULE,
                  NARRATIVE_REVIEW_RULE)
PARITY_FIELDS = ("observed", "decision_record", "evidence_store", "extracted", "intake_issues", "error_detail", "fixture")


class _BatchArchive(DocumentArchive):
    """Serialize archive writes shared by the workers, using the frozen archive implementation."""

    def __init__(self, root):
        super().__init__(root)
        self._write_lock = Lock()

    def save(self, data):
        with self._write_lock:
            return super().save(data)


def _digest(data):
    return sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def _verified(path, expected):
    raw = path.read_bytes()
    if _digest(raw) != expected:
        raise ValueError(f"frozen input differs: {path}")
    return raw


def _fixture(directory, case):
    form = case["format"]
    if form == "missing":
        return []
    name = "estimate.txt" if form == "text" else "estimate.pdf"
    path = directory / name
    if form == "text":
        path.write_text("\n".join(case["lines"]) + "\n", encoding="utf-8")
    elif form == "corrupt_pdf":
        path.write_bytes(b"Intentionally unreadable synthetic fixture.")
    elif form in ("digital", "scan"):
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen.canvas import Canvas

        canvas = Canvas(str(path), pagesize=(600, 420), invariant=True)
        if form == "digital":
            for index, line in enumerate(case["lines"]):
                canvas.drawString(52, 350 - index * 30, line)
        else:
            from PIL import Image, ImageDraw, ImageFilter, ImageFont

            image = Image.new("RGB", (1200, 840), "#f9f7ef")
            draw = ImageDraw.Draw(image)
            for index, line in enumerate(case["lines"]):
                draw.text((105, 130 + index * 95), line, font=ImageFont.load_default(size=42), fill="#17252e")
            image = image.resize((320, 224)).resize((1200, 840)).filter(ImageFilter.GaussianBlur(3))
            canvas.drawImage(ImageReader(image), 0, 0, width=600, height=420)
        canvas.showPage()
        canvas.save()
    else:
        raise ValueError(f"unsupported holdout fixture: {form}")
    return [name]


def _execute(case, directory, archive, clause_text, clause_version, parser, coverage_rule):
    directory.mkdir(parents=True, exist_ok=True)
    references = _fixture(directory, case)
    claim = {
        "claim_id": f'HOLDOUT-{case["id"]}', "policy_id": f'POL-HOLDOUT-{case["id"]}',
        "incident": {"date": case["incident_date"], "type": case["incident_type"], "description": case["description"]},
        "estimated_amount_eur": case["declared_amount"], "attachments": references,
    }
    policy = {
        "policy_id": claim["policy_id"], "product": "synthetic-holdout",
        "effective_from": case["effective_from"], "effective_to": case["effective_to"],
        "coverage": case["coverage"], "deductible_eur": case["deductible"],
    }
    claim_version, policy_version = (archive.save(json.dumps(record, indent=2).encode()) for record in (claim, policy))
    stages = {}
    row = {"id": case["id"], "format": case["format"], "stages": stages, "intake_issues": [],
           "extracted": {}, "decision_record": None, "evidence_store": None, "error_detail": None,
           "fixture": {"file": references[0], "sha256": sha256((directory / references[0]).read_bytes()).hexdigest(),
                       "passages": case.get("lines", [])} if references else None}
    stage = "intake"
    started = perf_counter()
    try:
        intake = build_evidence_store(
            claim, policy, references, fixture_dir=directory, archive=archive,
            claim_version=claim_version, policy_version=policy_version,
        )
        if parser == "locale-v3":
            from vericlaim.intake.exact_cent_estimate import recover_exact_cent_fields

            intake = recover_exact_cent_fields(intake, archive)
        elif parser == "locale-v2":
            from vericlaim.intake.locale_estimate import recover_locale_fields

            intake = recover_locale_fields(intake, archive)
        row["intake_issues"] = intake["consistency"]["issues"].copy()
        row["extracted"] = {
            attrs["kind"]: attrs["value"] for fact in intake["evidences"]
            if (attrs := fact["attributes"])["kind"] in FIELDS
        }
        stages[stage] = {"status": "review_issue" if row["intake_issues"] else "ok",
                         "ms": (perf_counter() - started) * 1000}
        stage, started = "checks", perf_counter()
        finding = {}
        if case.get("finding") or case.get("dispute"):
            by_kind = {fact["attributes"]["kind"]: fact["evidence_id"] for fact in intake["evidences"]}
            if case.get("finding") == "earlier_incident":
                finding["earlier_estimate_id"] = by_kind["estimate_date"]
            if "dispute" in case:
                finding["disputed_fact_ids"] = (by_kind[case["dispute"]],)
        store = enrich_evidence_store(intake, clause_text, clause_version=clause_version,
                                      clause_ref="contracts/auto-policy-synthetic.md", **finding)
        row["evidence_store"] = store
        stages[stage] = {"status": "ok", "ms": (perf_counter() - started) * 1000}
        stage, started = "arbiter", perf_counter()
        if coverage_rule == NARRATIVE_REVIEW_RULE:
            from vericlaim.decision.narrative_review import arbitrate_with_narrative_review

            decision = arbitrate_with_narrative_review(store)
        elif coverage_rule == COMPETING_COVERAGE_RULE:
            from vericlaim.decision.competing_coverage_facts import arbitrate_with_competing_coverage_facts

            decision = arbitrate_with_competing_coverage_facts(store)
        elif coverage_rule == "guarded-exclusion-v4":
            from vericlaim.decision.guarded_policy_decline import arbitrate_with_review_guards

            decision = arbitrate_with_review_guards(store)
        elif coverage_rule == "clear-exclusion-v3":
            from vericlaim.decision.clear_policy_decline import arbitrate_with_clear_decline

            decision = arbitrate_with_clear_decline(store)
        else:
            decision = arbitrate(store)
        row["decision_record"] = decision
        row["observed"] = {"decision": decision["decision"], "route": decision["route"],
                           "payout": decision["eligible_amount_eur"], "error": None}
        stages[stage] = {"status": "ok", "ms": (perf_counter() - started) * 1000}
    except Exception as exc:
        if isinstance(exc, BlockingIOError) or getattr(exc, "winerror", None) == 32:
            raise RetryableWorkerError(f"{stage}: {exc}") from exc
        stages[stage] = {"status": "error", "ms": (perf_counter() - started) * 1000}
        code = exc.code if isinstance(exc, IntakeValidationError) else type(exc).__name__
        row["observed"] = {"decision": None, "route": "error", "payout": None, "error": code}
        row["error_detail"] = str(exc)
    return row


def _score_case(row, label):
    row["expected"] = label
    row["outcome_mismatches"] = [key for key in OUTCOMES if row["observed"][key] != label[key]]
    row["extraction_mismatches"] = [key for key in FIELDS if row["extracted"].get(key) != label[key]]
    decision, store = row["decision_record"], row["evidence_store"]
    index = {fact["evidence_id"]: fact for fact in store["evidences"]} if store else {}
    decision_citations = decision["citations"] if decision else []
    references = decision_citations + [
        ref for key in ("reasons", "discrepancies", "review_requests")
        for item in (decision[key] if decision else []) for ref in item["citations"]
    ]
    row["citation_references"] = len(set(references))
    row["unresolved_citations"] = sorted(set(references) - index.keys())
    cited_clauses = {
        index[ref]["attributes"].get("clause_id") for ref in decision_citations if ref in index
        and index[ref]["attributes"].get("kind") == "policy_clause"
    }
    row["missing_required_clauses"] = sorted(set(label["clauses"]) - cited_clauses)


def _timing(samples):
    if not samples:
        return {"n": 0, "mean_ms": None, "p95_ms": None}
    return {"n": len(samples), "mean_ms": mean(samples),
            "p95_ms": sorted(samples)[math.ceil(0.95 * len(samples)) - 1]}


def _aggregate(rows):
    routes = sorted({row[key]["route"] for row in rows for key in ("expected", "observed")})
    matrix = {gold: {actual: 0 for actual in routes} for gold in routes}
    for row in rows:
        matrix[row["expected"]["route"]][row["observed"]["route"]] += 1

    def ratio(numerator, denominator):
        return numerator / denominator if denominator else None

    route_metrics = {}
    for route in routes:
        tp = matrix[route][route]
        predicted = sum(matrix[gold][route] for gold in routes)
        expected = sum(matrix[route].values())
        route_metrics[route] = {"precision": ratio(tp, predicted), "recall": ratio(tp, expected),
                                "f1": ratio(2 * tp, expected + predicted),
                                "expected": expected, "predicted": predicted}
    stages = {
        name: {**_timing([row["stages"][name]["ms"] for row in rows if name in row["stages"]]),
               "outcomes": dict(Counter(row["stages"].get(name, {}).get("status", "skipped") for row in rows))}
        for name in STAGES
    }
    labelled_fields = [(row, field) for row in rows for field in FIELDS if row["expected"][field] is not None]
    readable = [(row, field) for row, field in labelled_fields if row["format"] != "scan"]

    def extraction(fields):
        return {"exact": sum(row["extracted"].get(field) == row["expected"][field] for row, field in fields),
                "labelled": len(fields)}

    decisions = [row for row in rows if row["decision_record"]]
    subcent = [row for row in rows if "nonzero-subcent" in row["tags"]]
    premature = [row["id"] for row in rows if row["expected"]["route"] == "human_review"
                 and row["observed"]["route"] == "automatic" and row["observed"]["decision"] == "not_covered"]
    return {
        "cases": len(rows),
        "joint_agreement": sum(not row["outcome_mismatches"] for row in rows),
        "decision_agreement_eligible": {
            "exact": sum(row["observed"]["decision"] == row["expected"]["decision"]
                         for row in rows if row["expected"]["route"] != "error"),
            "labelled": sum(row["expected"]["route"] != "error" for row in rows),
        },
        "route_agreement": sum(row["observed"]["route"] == row["expected"]["route"] for row in rows),
        "route_confusion_expected_by_observed": matrix,
        "route_metrics": route_metrics,
        "review_rate": ratio(sum(row["observed"]["route"] in ("human_review", "fraud_review") for row in rows), len(rows)),
        "extraction_all_labelled_fields": extraction(labelled_fields),
        "extraction_readable_labelled_fields": extraction(readable),
        "unexpected_fields": sum(row["expected"][field] is None and field in row["extracted"]
                                 for row in rows for field in FIELDS),
        "estimate_issue_counts": dict(Counter(code for row in rows for code in row["intake_issues"])),
        "decisions_without_valid_citations": sum(not row["citation_references"] or bool(row["unresolved_citations"])
                                                 for row in decisions),
        "decision_count": len(decisions),
        "decisions_missing_required_clauses": sum(bool(row["missing_required_clauses"]) for row in decisions),
        "review_score_counts": dict(Counter(str(row["decision_record"]["fraud_score"]) for row in decisions)),
        "safety_checks": {
            "premature_declines": premature,
            "nonzero_subcent_cases": len(subcent),
            "nonzero_subcent_amounts_extracted": [row["id"] for row in subcent if "estimate_amount" in row["extracted"]],
            "nonzero_subcent_automatic_routes": [row["id"] for row in subcent if row["observed"]["route"] == "automatic"],
            "nonzero_subcent_payouts": [row["id"] for row in subcent if row["observed"]["payout"] is not None],
        },
        "stage_metrics": stages,
        "processing": _timing([sum(item["ms"] for item in row["stages"].values()) for row in rows]),
    }


def _run_batch(cases, output, policy_bytes, workers, parser, coverage_rule):
    archive = _BatchArchive(output / "documents")
    clause_version = archive.save(policy_bytes)
    clause_text = policy_bytes.decode("utf-8")

    def worker(case):
        try:
            return _execute(case, output / "fixtures" / case["id"], archive, clause_text, clause_version,
                            parser, coverage_rule)
        except OSError as exc:
            if isinstance(exc, BlockingIOError) or getattr(exc, "winerror", None) == 32:
                raise RetryableWorkerError(f"worker setup: {exc}") from exc
            raise

    start = perf_counter()
    results = run_jobs(cases, worker, workers=workers)
    wall_ms = (perf_counter() - start) * 1000
    rows = []
    for case, result in zip(cases, results, strict=True):
        row = result.value
        if row is None:
            last_error = result.errors[-1]
            row = {
                "id": case["id"], "format": case["format"], "stages": {},
                "intake_issues": [], "extracted": {}, "decision_record": None, "evidence_store": None, "fixture": None,
                "error_detail": last_error["message"],
                "observed": {"decision": None, "route": "error", "payout": None, "error": "worker_failed"},
            }
        row["worker"] = {
            "status": "failed" if result.value is None else "recovered" if result.errors else "completed",
            "attempts": result.attempts,
            "elapsed_ms": result.elapsed_ms,
            "errors": list(result.errors),
        }
        row["tags"] = case.get("tags", [])
        rows.append(row)
    return rows, {
        "workers": workers,
        "wall_ms": wall_ms,
        "worker_outcomes": dict(Counter(row["worker"]["status"] for row in rows)),
    }


def _compare_runs(serial, parallel):
    if [row["id"] for row in serial] != [row["id"] for row in parallel]:
        raise ValueError("serial and parallel results must contain the same ordered case IDs")
    mismatches = {}
    for left, right in zip(serial, parallel, strict=True):
        fields = [field for field in PARITY_FIELDS if left[field] != right[field]]
        if fields:
            mismatches[left["id"]] = fields
    return {
        "matches": not mismatches,
        "cases": len(serial),
        "fields_compared": list(PARITY_FIELDS),
        "mismatches": mismatches,
    }


def _verify_archive(rows, directory):
    archive = DocumentArchive(directory)
    references = {}
    for row in rows:
        store = row["evidence_store"]
        for fact in store["evidences"] if store else ():
            version_id = fact.get("attributes", {}).get("document_version")
            if version_id:
                references.setdefault(version_id, fact)
    errors = {}
    for version_id, fact in references.items():
        try:
            archive.reopen(fact)
        except (OSError, ValueError) as exc:
            errors[version_id] = str(exc)
    return {"versions": len(references), "errors": errors}


def _write_report(path, report):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write((json.dumps(report, indent=2) + "\n").encode("utf-8"))
            stream.close()
            os.replace(staged, path)
        finally:
            staged.unlink(missing_ok=True)


def run_holdout(output, *, workers=1, verify_parity=False, parser="frozen", coverage_rule="frozen", suite="original"):
    if type(workers) is not int or workers < 1 or (verify_parity and workers == 1):
        raise ValueError("use a positive worker count, and at least two workers for parity verification")
    if parser not in PARSERS:
        raise ValueError("unknown estimate parser")
    if coverage_rule not in COVERAGE_RULES:
        raise ValueError("unknown coverage rule")
    suites = {"original": SUITE, "fresh-v3": FRESH_SUITE, "unseen-v5": UNSEEN_SUITE,
              "narratives-v6": NARRATIVE_SUITE}
    if suite not in suites:
        raise ValueError("unknown holdout suite")
    suite_path = suites[suite]
    lock_path = suite_path / "lock.json"
    lock = json.loads(lock_path.read_bytes())
    variant = {"parser": parser, "coverage_rule": coverage_rule}
    rules = lock["rules"].copy()
    if suite == "original" and (parser == "locale-v3" or coverage_rule == "guarded-exclusion-v4"):
        raise ValueError("guarded and exact-cent candidates require a holdout that locks both variants")
    if coverage_rule == NARRATIVE_REVIEW_RULE:
        if suite != "narratives-v6":
            raise ValueError("narrative review requires the narrative holdout retest lock")
        extension = json.loads((suite_path / "narrative-review-v6.lock.json").read_bytes())
        _verified(lock_path, extension["parent_lock_sha256"])
        if variant != extension["variant"]:
            raise ValueError("parser and coverage rule do not match the narrative review lock")
        rules.update(extension["rules"])
    elif coverage_rule == COMPETING_COVERAGE_RULE and suite != "narratives-v6":
        if suite != "unseen-v5":
            raise ValueError("competing coverage requires the unseen holdout retest lock")
        extension = json.loads((suite_path / "competing-coverage-v5.lock.json").read_bytes())
        _verified(lock_path, extension["parent_lock_sha256"])
        if variant != extension["variant"]:
            raise ValueError("parser and coverage rule do not match the competing coverage lock")
        rules.update(extension["rules"])
    elif suite == "fresh-v3" and coverage_rule == "guarded-exclusion-v4":
        extension_path = suite_path / "guarded-v4.lock.json"
        extension = json.loads(extension_path.read_bytes())
        _verified(lock_path, extension["parent_lock_sha256"])
        selected = extension
        if parser == "locale-v3":
            selected = json.loads((suite_path / "exact-cents-v5.lock.json").read_bytes())
            _verified(extension_path, selected["parent_lock_sha256"])
        if variant != selected["variant"]:
            raise ValueError("parser and coverage rule do not match the guarded candidate lock")
        rules.update(extension["rules"])
        rules.update(selected["rules"])
    elif "variants" in lock and variant not in lock["variants"]:
        raise ValueError("parser and coverage rule do not match a locked variant for this suite")
    previous = output / "holdout.json"
    if previous.exists():
        recorded = json.loads(previous.read_bytes())
        recorded_parser = recorded.get("parser", {}).get("name", "frozen")
        if recorded_parser != parser:
            raise ValueError("output already contains a different parser; choose a separate output directory")
        if recorded.get("coverage_rule", {}).get("name", "frozen") != coverage_rule:
            raise ValueError("output already contains a different coverage rule; choose a separate output directory")
        if recorded.get("lock", {}).get("input_sha256") != lock["input_sha256"]:
            raise ValueError("output already contains a different holdout; choose a separate output directory")
    for relative, digest in rules.items():
        _verified(ROOT / relative, digest)
    manifest = json.loads(_verified(suite_path / "inputs.json", lock["input_sha256"]))
    cases = [{**manifest["defaults"], **case} for case in manifest["cases"]]
    ids = [case["id"] for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("holdout case IDs must be unique")
    output.mkdir(parents=True, exist_ok=True)
    policy_bytes = CLAUSES.read_bytes()
    parser_version = {"name": parser}
    if parser == "locale-v2":
        path = "src/vericlaim/intake/locale_estimate.py"
        parser_version["sha256"] = rules[path] if path in rules else _digest((ROOT / path).read_bytes())
    elif parser == "locale-v3":
        parser_version["sha256"] = rules["src/vericlaim/intake/exact_cent_estimate.py"]
    coverage_version = {"name": coverage_rule}
    if coverage_rule == "clear-exclusion-v3":
        coverage_version["sha256"] = _digest((ROOT / "src/vericlaim/decision/clear_policy_decline.py").read_bytes())
    elif coverage_rule == "guarded-exclusion-v4":
        coverage_version["sha256"] = rules["src/vericlaim/decision/guarded_policy_decline.py"]
    elif coverage_rule == COMPETING_COVERAGE_RULE:
        coverage_version["sha256"] = rules[COMPETING_COVERAGE_PATH]
    elif coverage_rule == NARRATIVE_REVIEW_RULE:
        coverage_version["sha256"] = rules[NARRATIVE_REVIEW_PATH]
    versions = {"parser": parser_version, "coverage_rule": coverage_version}
    if verify_parity:
        serial, serial_run = _run_batch(cases, output / "serial-reference", policy_bytes, 1, parser, coverage_rule)
    rows, run = _run_batch(cases, output, policy_bytes, workers, parser, coverage_rule)
    parity = _compare_runs(serial, rows) if verify_parity else None
    if parity is not None:
        parity["archives"] = {
            "serial": _verify_archive(serial, output / "serial-reference" / "documents"),
            "parallel": _verify_archive(rows, output / "documents"),
        }
        parity["matches"] &= not any(item["errors"] for item in parity["archives"].values())
    labels = json.loads(_verified(suite_path / "labels.json", lock["label_sha256"]))
    by_id = {label[0]: dict(zip(labels["columns"], label, strict=True)) for label in labels["cases"]}
    if set(ids) != by_id.keys() or len(by_id) != len(labels["cases"]):
        raise ValueError("holdout labels do not match input IDs exactly")
    for row in rows:
        _score_case(row, by_id[row["id"]])
    report = {"lock": lock, **versions, "pypdf_version": version("pypdf"), "execution": run,
              "metrics": _aggregate(rows), "cases": rows}
    if parity is not None:
        pair_id = uuid4().hex
        report["serial_reference"] = serial_run
        report["parity"] = parity
        report["pair_id"] = pair_id
        for row in serial:
            _score_case(row, by_id[row["id"]])
        _write_report(output / "serial-reference" / "holdout.json", {
            "lock": lock, **versions, "pypdf_version": report["pypdf_version"], "execution": serial_run,
            "metrics": _aggregate(serial), "cases": serial, "pair_id": pair_id,
        })
    _write_report(output / "holdout.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--suite", choices=("original", "fresh-v3", "unseen-v5", "narratives-v6"), default="original",
                        help="Select one of the locked synthetic holdout sets.")
    parser.add_argument("--workers", type=int, default=1, help="Maximum number of independent claims in flight.")
    parser.add_argument("--verify-parity", action="store_true", help="Compare with a separate serial run.")
    parser.add_argument("--parser", choices=PARSERS, default="frozen", help="Select the frozen or candidate intake parser.")
    parser.add_argument("--coverage-rule", choices=COVERAGE_RULES, default="frozen",
                        help="Select the frozen arbiter or the clear-decline candidate.")
    args = parser.parse_args()
    if args.workers < 1 or (args.verify_parity and args.workers == 1):
        parser.error("use a positive worker count, and at least two workers for parity verification")
    if args.coverage_rule == NARRATIVE_REVIEW_RULE:
        default_directory = "vericlaim-narratives-review-v6"
    elif args.suite == "narratives-v6":
        default_directory = ("vericlaim-narratives-competing" if args.coverage_rule == COMPETING_COVERAGE_RULE
                             else "vericlaim-narratives-guarded")
    elif args.coverage_rule == COMPETING_COVERAGE_RULE:
        default_directory = "vericlaim-unseen-competing-coverage"
    elif args.suite == "unseen-v5":
        default_directory = "vericlaim-unseen-exact-cents" if args.parser == "locale-v3" else "vericlaim-unseen-baseline"
    elif args.parser == "locale-v3":
        default_directory = "vericlaim-fresh-exact-cents"
    elif args.coverage_rule == "guarded-exclusion-v4":
        default_directory = "vericlaim-fresh-guarded"
    elif args.suite == "fresh-v3":
        default_directory = "vericlaim-fresh-baseline" if args.coverage_rule == "frozen" else "vericlaim-fresh-improved"
    elif args.coverage_rule == "clear-exclusion-v3":
        default_directory = "vericlaim-holdout-coverage-v3" if args.parser == "locale-v2" else "vericlaim-holdout-coverage-only"
    else:
        default_directory = "vericlaim-holdout" if args.parser == "frozen" else "vericlaim-holdout-parser-v2"
    output = args.output or Path("data/raw") / default_directory
    report = run_holdout(output, workers=args.workers, verify_parity=args.verify_parity, parser=args.parser,
                         coverage_rule=args.coverage_rule, suite=args.suite)
    print(json.dumps(report["metrics"], indent=2))
    print("Execution:", json.dumps(report["execution"]))
    if args.verify_parity:
        print("Serial reference:", json.dumps(report["serial_reference"]))
        print("Parity:", json.dumps(report["parity"]))
    for row in report["cases"]:
        if row["outcome_mismatches"] or row["extraction_mismatches"] or row["missing_required_clauses"]:
            print(f'{row["id"]}: outcome={row["outcome_mismatches"]}, fields={row["extraction_mismatches"]}, '
                  f'missing clauses={row["missing_required_clauses"]}')
    print(output / "holdout.json")
    unexpected_errors = [row for row in report["cases"]
                         if row["observed"]["route"] == "error" and "error" in row["outcome_mismatches"]]
    if unexpected_errors or (args.verify_parity and not report["parity"]["matches"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()

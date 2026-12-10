from copy import deepcopy
from decimal import Decimal
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

from vericlaim.decision.arbiter import arbitrate
from vericlaim.decision.checks import enrich_evidence_store
from vericlaim.decision.replay import compare_assessments
from vericlaim.demo import FIXTURES
from vericlaim.evaluation import contrast_baseline, write_synthetic_pdf
from vericlaim.intake import build_evidence_store


EXPERIMENTS = {
    "date": ("Estimate date", "2026-11-19", "Move the estimate back one day"),
    "amount": ("Estimate total", 1850.01, "Add one cent to the estimate"),
    "deductible": ("Policy deductible", 450, "Raise the deductible to €450"),
}


def run_experiment(name):
    """Replay one synthetic input change through the assessor in an isolated workspace."""
    if name not in EXPERIMENTS:
        raise ValueError("choose a supplied experiment")
    claim, policy, estimate = contrast_baseline()
    rules = (FIXTURES / "contracts" / "auto-policy-synthetic.md").read_text(encoding="utf-8")
    _, new_value, _ = EXPERIMENTS[name]
    key = {"date": "estimate_date", "amount": "estimate_amount", "deductible": "deductible_eur"}[name]
    old_value = (estimate if key in estimate else policy)[key]
    stores = []
    with TemporaryDirectory() as temporary:
        for directory, changed in (("baseline", False), ("variant", True)):
            area = Path(temporary) / directory
            area.mkdir()
            policy_copy, estimate_copy = deepcopy(policy), deepcopy(estimate)
            if changed:
                (estimate_copy if key in estimate_copy else policy_copy)[key] = new_value
            write_synthetic_pdf(area / "estimate.pdf", estimate_copy)
            intake = build_evidence_store(claim, policy_copy, claim["attachments"], fixture_dir=area)
            stores.append(enrich_evidence_store(intake, rules))
    return {
        "values": (old_value, new_value),
        "stores": stores,
        "decisions": [arbitrate(store) for store in stores],
        "changes": compare_assessments(*stores),
    }


def _card(title, decision):
    payout = decision["eligible_amount_eur"]
    amount = "No payout" if payout is None else f"€{payout:,.2f}"
    route = decision["route"].replace("_", " ").capitalize()
    requests = "".join(f'<li>{escape(item["message"])}</li>' for item in decision["review_requests"])
    return (f'<article><h2>{title}</h2><p><strong>{escape(route)}</strong></p><p class="lab-amount">{amount}</p>'
            f'<p class="detail">Review score {decision["fraud_score"]:.2f}</p>'
            + (f"<ul>{requests}</ul>" if requests else "") + "</article>")


def render_lab(name, css):
    experiment = run_experiment(name)
    label, _, _ = EXPERIMENTS[name]
    old, new = experiment["values"]
    before, after = experiment["decisions"]
    if before["eligible_amount_eur"] is not None and after["eligible_amount_eur"] is not None:
        difference = Decimal(str(after["eligible_amount_eur"])) - Decimal(str(before["eligible_amount_eur"]))
        verdict = f"Route unchanged · payout {'increased' if difference > 0 else 'decreased'} by €{abs(difference):,.2f}"
    else:
        verdict = f'{before["route"].replace("_", " ").capitalize()} → {after["route"].replace("_", " ")}'
    changes = experiment["changes"]["checks"]["changed"]
    facts = {fact["evidence_id"]: fact for fact in experiment["stores"][1]["evidences"]}
    check_rows = []
    for change in changes:
        prior, current = change["before"], change["after"]
        attrs = current["attributes"]
        sources = []
        for ref in attrs["citations"]:
            item = facts[ref]
            source = item["attributes"].get("passage", item["claim"])
            sources.append(f'<li>{escape(source)} <span class="detail">· {escape(item["source_ref"])}</span></li>')
        status = f'{prior["attributes"]["status"]} → {attrs["status"]}'
        check_label = attrs["code"].replace("_", " ").capitalize()
        check_rows.append(f'<details{ " open" if attrs["code"] in ("estimate_date_alignment", "estimate_amount_alignment", "deductible_inputs") else ""}>'
                          f'<summary>{escape(check_label)} · {escape(attrs["clause_id"])} · {escape(status)}</summary>'
                          f'<p>{escape(current["claim"])}</p><ul>{"".join(sources)}</ul></details>')
    choices = "".join(
        f'<a href="/lab?{urlencode({"change": key})}"{" aria-current=page" if key == name else ""}>{escape(item[2])}</a>'
        for key, item in EXPERIMENTS.items()
    )
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<title>VeriClaim decision lab</title><style>{css}'
        '.lab-amount{color:#07685e;font-size:34px;font-weight:750}.lab-choices{flex-wrap:wrap}.lab-choices a{'
        'border:1px solid #bdd4d3;padding:7px 11px;border-radius:7px}.lab-choices a[aria-current=page]{background:#e1f3ee}'
        '</style><main><header><h1>Change one fact</h1><a href="/">Back to review</a></header>'
        '<p>Choose a change to the same synthetic claim. Both decisions run again through VeriClaim.</p>'
        f'<nav class="lab-choices" aria-label="Experiments">{choices}</nav>'
        f'<section><span class="detail">{escape(label)}</span><h2>{escape(str(old))} → {escape(str(new))}</h2>'
        f'<p><strong>{escape(verdict)}</strong></p></section>'
        f'<div class="columns">{_card("Baseline", before)}{_card("After the change", after)}</div>'
        f'<section><h2>Changed checks and supporting evidence</h2>{"".join(check_rows)}</section></main></html>'
    )

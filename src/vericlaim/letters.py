"""Draft claimant letters from a decision record and its EvidenceStore.

The draft is deterministic and only restates what the decision cites: the outcome, the amounts used
for payment, the clauses applied and the documents the claimant must send. Reviewer tasks (verify,
reconcile, confirm) go into an internal note that is never part of the letter. Fraud routing is not
disclosed to the claimant and no wording suggests an accusation: the letter announces a complementary
review. Every draft is marked for validation by a claims handler.
"""

from __future__ import annotations


CLAIMANT_REQUESTS = {
    "Provide a readable repair estimate for the declared accident.":
        "un devis de réparation lisible correspondant au sinistre déclaré",
    "Provide a readable repair estimate with selectable text; the supplied PDF contains an image-only page.":
        "un devis de réparation au format texte (le PDF transmis ne contient qu'une image)",
    "Provide a repair estimate for the current accident.": "un devis de réparation concernant le sinistre déclaré",
    "Provide a description of the declared accident.": "une description des circonstances du sinistre",
    "Provide comparable declared and estimated amounts in EUR.": "le montant déclaré et le montant du devis, en euros",
    "Provide photos showing the declared damage, or confirm the damage on inspection.":
        "des photos montrant les dommages déclarés, ou vos disponibilités pour une expertise du véhicule",
    "Provide readable photos of the damaged area.": "des photos lisibles de la zone endommagée",
    "Provide the declared accident date.": "la date du sinistre",
}


CLAUSE_TITLES = {"C-01": "dommages collision", "C-02": "panne mécanique", "C-03": "justificatifs du sinistre",
                 "C-04": "vérifications complémentaires", "C-05": "franchise"}


def _messages(decision):
    return "; ".join(reason["message"].rstrip(".") for reason in decision["reasons"] if reason["status"] != "met")


def _facts(store):
    return {fact["evidence_id"]: fact for fact in store["evidences"]}


def _value(store, kind):
    return next((fact["attributes"].get("value") for fact in store["evidences"]
                 if fact.get("attributes", {}).get("kind") == kind), None)


def _clauses(decision, store):
    facts = _facts(store)
    seen = {}
    for ref in decision["citations"]:
        attrs = facts[ref]["attributes"]
        if attrs.get("kind") == "policy_clause":
            seen[attrs["clause_id"]] = attrs["title"]
    return seen


def _euro(value):
    return f"{value:,.2f} EUR".replace(",", " ").replace(".00 EUR", " EUR")


def explanation(decision, store):
    """One-paragraph French explanation used in results files and letters."""
    clauses = _clauses(decision, store)
    if decision["decision"] == "covered":
        estimate, deductible = _value(store, "estimate_amount"), _value(store, "policy_deductible_eur")
        text = (f"Collision couverte ({', '.join(clauses)}). Le montant éligible est le devis de {_euro(estimate)} "
                f"moins la franchise de {_euro(deductible)}, soit {_euro(decision['eligible_amount_eur'])}.")
        if any(reason["code"].startswith("image_") for reason in decision["reasons"]):
            text += " Les photos montrent des dommages compatibles avec la zone déclarée."
        return text
    if decision["decision"] == "not_covered":
        return f"Sinistre exclu de la garantie collision ({', '.join(clauses)}) : panne mécanique sans collision."
    if decision["route"] == "fraud_review":
        return ("Dossier transmis à un gestionnaire pour une vérification complémentaire : "
                + _messages(decision) + ". Ces signaux ne constituent pas une preuve de fraude.")
    return ("Dossier transmis à un gestionnaire : "
            + _messages(decision) + ".")


def draft_letter(decision, store, *, today=None):
    from datetime import date

    today = today or date.today().isoformat()
    claim_id = decision["claim_id"]
    clauses = _clauses(decision, store)
    claimant = [CLAIMANT_REQUESTS[r["message"]] for r in decision["review_requests"] if r["message"] in CLAIMANT_REQUESTS]
    internal = [r for r in decision["review_requests"] if r["message"] not in CLAIMANT_REQUESTS]
    lines = [f"# Projet de lettre - dossier {claim_id}", "",
             "> **PROJET généré automatiquement, à valider par un gestionnaire avant tout envoi.**", "",
             f"Le {today}", "", "Madame, Monsieur,", "",
             f"Nous avons bien reçu votre déclaration de sinistre automobile (dossier {claim_id}).", ""]
    if decision["decision"] == "covered":
        lines += [f"Après examen, nous vous confirmons la prise en charge de votre sinistre au titre de la garantie "
                  f"dommages collision. Le montant de l'indemnité s'élève à **{_euro(decision['eligible_amount_eur'])}**, "
                  f"soit le montant de votre devis de réparation ({_euro(_value(store, 'estimate_amount'))}) diminué de la "
                  f"franchise prévue à votre contrat ({_euro(_value(store, 'policy_deductible_eur'))}).", ""]
    elif decision["decision"] == "not_covered":
        lines += ["Après examen, nous ne sommes pas en mesure de prendre en charge ce sinistre au titre de la garantie "
                  "dommages collision : votre déclaration fait état d'une panne mécanique survenue sans collision, "
                  "situation exclue par votre contrat.", "",
                  "Si une collision est à l'origine de la panne, vous pouvez nous transmettre tout élément "
                  "complémentaire ; votre dossier sera alors réexaminé.", ""]
    else:
        lines += ["Votre dossier fait l'objet d'un examen complémentaire par l'un de nos gestionnaires. "
                  "Aucune décision n'a encore été prise.", ""]
        if claimant:
            lines += ["Afin de poursuivre l'instruction, merci de nous transmettre :", ""]
            lines += [f"- {item} ;" for item in dict.fromkeys(claimant)] + [""]
        lines += ["Nous reviendrons vers vous dès que l'examen sera terminé.", ""]
    if clauses and decision["route"] == "automatic":  # pending reviews do not disclose internal checks
        lines += ["Clauses de votre contrat appliquées : "
                  + ", ".join(f"{code} ({CLAUSE_TITLES.get(code, title)})" for code, title in clauses.items()) + ".", ""]
    lines += ["Nous vous prions d'agréer, Madame, Monsieur, nos salutations distinguées.", "",
              "Le service sinistres", "", "---", "", "## Traçabilité (interne, ne pas envoyer)", "",
              f"- Moteur de décision : `{decision.get('engine', 'base')}`",
              f"- Décision : `{decision['decision']}` / route `{decision['route']}` / score de risque {decision['fraud_score']}",
              f"- Explication : {explanation(decision, store)}",
              "- Preuves citées :"]
    facts = _facts(store)
    for ref in decision["citations"]:
        fact = facts[ref]
        lines.append(f"  - `{ref[:40]}…` ({fact['source_type']}, `{fact.get('source_ref', '')}`) : {fact['claim'][:110]}")
    if internal:
        lines += ["- Tâches du gestionnaire :"] + [f"  - {r['message']}" for r in internal]
    return "\n".join(lines) + "\n"

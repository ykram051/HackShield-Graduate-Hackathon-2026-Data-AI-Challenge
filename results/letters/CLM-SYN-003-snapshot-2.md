# Projet de lettre - dossier CLM-SYN-003

> **PROJET généré automatiquement, à valider par un gestionnaire avant tout envoi.**

Le 2026-12-10

Madame, Monsieur,

Nous avons bien reçu votre déclaration de sinistre automobile (dossier CLM-SYN-003).

Votre dossier fait l'objet d'un examen complémentaire par l'un de nos gestionnaires. Aucune décision n'a encore été prise.

Afin de poursuivre l'instruction, merci de nous transmettre :

- un devis de réparation concernant le sinistre déclaré ;

Nous reviendrons vers vous dès que l'examen sera terminé.

Nous vous prions d'agréer, Madame, Monsieur, nos salutations distinguées.

Le service sinistres

---

## Traçabilité (interne, ne pas envoyer)

- Moteur de décision : `image-evidence-v8`
- Décision : `undetermined` / route `fraud_review` / score de risque 0.6
- Explication : Dossier transmis à un gestionnaire pour une vérification complémentaire : The supplied estimate is for an earlier incident; A current EUR estimate and policy deductible are required to calculate payment; A submitted photo matches a photo already submitted with claim(s) CLM-SYN-001. Ces signaux ne constituent pas une preuve de fraude.
- Preuves citées :
  - `ev-c-03-31d2373f5d616a2f3e3ef4f46f9aac4d…` (contract, `contracts/auto-policy-synthetic.md#L11`) : The claimant must provide a description of the incident and reasonable evidence of the damage. Missing evidenc
  - `ev-incident-description-e3439a3627859917…` (form, `claims.json#/2/incident/description`) : incident description: Major damage reported after an alleged overnight incident.
  - `ev-incident-date-5cd59be5980c3ed3d4e0edb…` (form, `claims.json#/2/incident/date`) : incident date: 2026-11-25
  - `ev-estimate-date-9ce9daecdabbf0731e450ba…` (pdf, `../sample-claim/repair-estimate.txt#L6`) : estimate date: 2026-11-18
  - `ev-earlier-estimate-45a00c2d5b8caa5f439c…` (form, `review#earlier-estimate`) : Reviewer confirmed the estimate belongs to an earlier incident.
  - `ev-c-05-31802d83b9edebab3078fc0d98cd12d3…` (contract, `contracts/auto-policy-synthetic.md#L19`) : When a covered claim is accepted, the deductible stated in the policy is subtracted from the eligible repair a
  - `ev-policy-deductible-eur-664761c8a7faffa…` (contract, `policies.json#/2/deductible_eur`) : policy deductible eur: 750
  - `ev-c-04-a9ac11fb4a9a4d43aea4046f2a8e3c6f…` (contract, `contracts/auto-policy-synthetic.md#L15`) : Material contradictions between the declared date, the damage description, the repair estimate and available h
  - `ev-image-prior-use-e60c416134e1afd4c5567…` (image, `image-history#CLM-SYN-001`) : image prior use: {'claim_id': 'CLM-SYN-001', 'incident_date': '2026-11-17', 'photo': '../sample-claim/damage-l
- Tâches du gestionnaire :
  - Verify whether the photo belongs to this accident; it matches a photo from an earlier claim.

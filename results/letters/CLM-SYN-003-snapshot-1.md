# Projet de lettre - dossier CLM-SYN-003

> **PROJET généré automatiquement, à valider par un gestionnaire avant tout envoi.**

Le 2026-12-10

Madame, Monsieur,

Nous avons bien reçu votre déclaration de sinistre automobile (dossier CLM-SYN-003).

Votre dossier fait l'objet d'un examen complémentaire par l'un de nos gestionnaires. Aucune décision n'a encore été prise.

Nous reviendrons vers vous dès que l'examen sera terminé.

Nous vous prions d'agréer, Madame, Monsieur, nos salutations distinguées.

Le service sinistres

---

## Traçabilité (interne, ne pas envoyer)

- Moteur de décision : `image-evidence-v8`
- Décision : `undetermined` / route `fraud_review` / score de risque 0.92
- Explication : Dossier transmis à un gestionnaire pour une vérification complémentaire : The estimate date 2026-11-18 precedes the declared accident date 2026-11-25; The form reports EUR 9800 and the estimate reports EUR 1850; A submitted photo matches a photo already submitted with claim(s) CLM-SYN-001. Ces signaux ne constituent pas une preuve de fraude.
- Preuves citées :
  - `ev-c-01-93534054be6eb640cd1bfa2c78ad34c0…` (contract, `contracts/auto-policy-synthetic.md#L3`) : Collision damage is covered when the incident occurs between the policy effective dates and the reported damag
  - `ev-incident-type-ecb4e57abe1b26b1eec92ca…` (form, `claims.json#/2/incident/type`) : incident type: collision
  - `ev-incident-description-e3439a3627859917…` (form, `claims.json#/2/incident/description`) : incident description: Major damage reported after an alleged overnight incident.
  - `ev-incident-date-5cd59be5980c3ed3d4e0edb…` (form, `claims.json#/2/incident/date`) : incident date: 2026-11-25
  - `ev-policy-effective-from-f51c132de26bac9…` (contract, `policies.json#/2/effective_from`) : policy effective from: 2026-06-01
  - `ev-policy-effective-to-b44455bc6f305c2c5…` (contract, `policies.json#/2/effective_to`) : policy effective to: 2026-12-31
  - `ev-policy-coverage-a7eb7a58fb3eb21b64c93…` (contract, `policies.json#/2/coverage/0`) : policy coverage: collision_damage
  - `ev-c-04-a9ac11fb4a9a4d43aea4046f2a8e3c6f…` (contract, `contracts/auto-policy-synthetic.md#L15`) : Material contradictions between the declared date, the damage description, the repair estimate and available h
  - `ev-estimate-date-9ce9daecdabbf0731e450ba…` (pdf, `../sample-claim/repair-estimate.txt#L6`) : estimate date: 2026-11-18
  - `ev-form-amount-eur-b0ffa93d62981493fee3d…` (form, `claims.json#/2/estimated_amount_eur`) : form amount eur: 9800
  - `ev-estimate-amount-a5a1bc8b3a7143269443b…` (pdf, `../sample-claim/repair-estimate.txt#L5`) : estimate amount: 1850
  - `ev-estimate-currency-5152fad178ede404acb…` (pdf, `../sample-claim/repair-estimate.txt#L5`) : estimate currency: EUR
  - `ev-image-prior-use-e60c416134e1afd4c5567…` (image, `image-history#CLM-SYN-001`) : image prior use: {'claim_id': 'CLM-SYN-001', 'incident_date': '2026-11-17', 'photo': '../sample-claim/damage-l
- Tâches du gestionnaire :
  - Verify whether this estimate belongs to the declared accident.
  - Verify whether the photo belongs to this accident; it matches a photo from an earlier claim.

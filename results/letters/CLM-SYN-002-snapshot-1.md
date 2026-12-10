# Projet de lettre - dossier CLM-SYN-002

> **PROJET généré automatiquement, à valider par un gestionnaire avant tout envoi.**

Le 2026-12-10

Madame, Monsieur,

Nous avons bien reçu votre déclaration de sinistre automobile (dossier CLM-SYN-002).

Votre dossier fait l'objet d'un examen complémentaire par l'un de nos gestionnaires. Aucune décision n'a encore été prise.

Afin de poursuivre l'instruction, merci de nous transmettre :

- un devis de réparation lisible correspondant au sinistre déclaré ;
- des photos montrant les dommages déclarés, ou vos disponibilités pour une expertise du véhicule ;

Nous reviendrons vers vous dès que l'examen sera terminé.

Nous vous prions d'agréer, Madame, Monsieur, nos salutations distinguées.

Le service sinistres

---

## Traçabilité (interne, ne pas envoyer)

- Moteur de décision : `image-evidence-v8`
- Décision : `undetermined` / route `human_review` / score de risque 0
- Explication : Dossier transmis à un gestionnaire : The claim lacks complete repair evidence or an incident description; A current EUR estimate and policy deductible are required to calculate payment; The photos of the declared impact area show no visible damage.
- Preuves citées :
  - `ev-c-03-840addefc1cd060b932e1ce79e298395…` (contract, `contracts/auto-policy-synthetic.md#L11`) : The claimant must provide a description of the incident and reasonable evidence of the damage. Missing evidenc
  - `ev-incident-description-9d000f8bfb6865ce…` (form, `claims.json#/1/incident/description`) : incident description: Front impact at low speed.
  - `ev-intake-estimate-missing-db335631454c7…` (form, `intake#estimate_missing`) : Intake reported estimate_missing.
  - `ev-attachment-ref-fa1ab1a81bb5eccdb2a397…` (form, `claims.json#/1/attachments/0`) : attachment ref: ../sample-claim/damage-front-bumper.svg
  - `ev-c-05-39d958867ab5f6b88a4221ab2c28dd17…` (contract, `contracts/auto-policy-synthetic.md#L19`) : When a covered claim is accepted, the deductible stated in the policy is subtracted from the eligible repair a
  - `ev-policy-deductible-eur-d244b8005123581…` (contract, `policies.json#/1/deductible_eur`) : policy deductible eur: 500
  - `ev-c-01-eed30840b80a51dcd9cddf3758881aa7…` (contract, `contracts/auto-policy-synthetic.md#L3`) : Collision damage is covered when the incident occurs between the policy effective dates and the reported damag
  - `ev-image-damage-2b1805079a8eac4560803765…` (image, `../sample-claim/damage-front-bumper.svg#damage`) : image damage: {'visible': False, 'types': [], 'regions': 0}

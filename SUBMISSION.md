# Checklist de rendu

## A remettre

- [ ] depot lisible avec instructions d'installation ;
- [ ] prototype executable sur au moins un dossier complet ;
- [ ] schema ou contrat de l'EvidenceStore ;
- [ ] au moins une decision avec citations verifiables ;
- [ ] score de fraude et explication des signaux ;
- [ ] cas d'erreur ou de revue humaine ;
- [ ] evaluation avec protocole et chiffres ;
- [ ] limites, cout, latence et risques ;
- [ ] presentation de 5 a 8 minutes ;
- [ ] aucune donnee personnelle ni secret dans le depot.

## Format de demonstration

1. Presenter le dossier entrant.
2. Montrer les sorties des specialistes.
3. Montrer l'EvidenceStore et les identifiants de preuves.
4. Afficher la decision, les citations et le score de fraude.
5. Executer un cas degrade et expliquer le comportement attendu.

## Parcours de soutenance VeriClaim (6 minutes)

| Temps | Montrer et expliquer |
| --- | --- |
| 0:00-0:45 | Presenter les entrees synthetiques et le rapport public. Le formulaire, le devis et le contrat alimentent l'EvidenceStore. |
| 0:45-1:30 | Lancer la demonstration depuis le README. Montrer la couverture de 001 a 1 550 EUR et la clause d'exclusion C-02 de 004. |
| 1:30-3:30 | Ouvrir 002 dans une nouvelle session. Televerser le devis degrade, montrer l'absence de paiement avant confirmation, confirmer la page 1, puis ouvrir le PDF cite pour le paiement de 3 700 EUR. |
| 3:30-4:15 | Montrer dans 003 les signaux provenant du meme devis. Le montant reste provisoire tant que le lien avec l'accident est incertain. Une confirmation d'accident anterieur declenche une demande de devis actuel. |
| 4:15-4:45 | Photos : `python -m vericlaim.demo --engine image-evidence-v8`. 003 reutilise la photo de 001 (signal C-04, score 0,92), et 002 garde la revue humaine car la photo avant ne montre pas de dommage. Ouvrir `results/letters/CLM-SYN-003-snapshot-1.md` : la lettre ne mentionne pas la fraude. |
| 4:45-5:30 | Montrer les resultats. Les quatre scenarios fournis concordent. Les contrastes passent de 5/6 a 6/6 sur les memes cas. Sur le jeu photo frais verrouille, v8 obtient 22/24 contre 15/24 sans photos. Les chiffres OCR concernent uniquement les scans testes. |
| 5:30-6:00 | Expliquer les limites. La confirmation a ete simulee. Le temps et l'exactitude des gestionnaires, la fraude reelle et la verification independante des dommages restent hors evaluation. |

Les commandes et le fichier de demonstration sont dans le [README](README.md). Le [rapport public](output/pdf/vericlaim-results.pdf) et le [protocole d'evaluation](data/synthetic-dataset/CONTRAST_EVALUATION.md) donnent les chiffres et hypotheses de cout. Avant l'envoi, verifier la liste des membres et roles avec l'equipe, garder les coordonnees privees hors du fork public, et confirmer la branche ou le lien demande par l'organisateur.

## Questions de soutenance

- Quelle partie est deterministe et quelle partie est probabiliste ?
- Comment empechez-vous l'arbitre d'utiliser une piece brute ?
- Comment detectez-vous une citation inventee ?
- Quels cas doivent obligatoirement etre transmis a un humain ?
- Qu'avez-vous mesure, et quelles erreurs restent non mesurees ?

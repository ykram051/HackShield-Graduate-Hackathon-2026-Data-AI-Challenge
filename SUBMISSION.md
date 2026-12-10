# Checklist de rendu

## A remettre

- [x] Depot lisible avec instructions d'installation.
- [x] Prototype executable avec les quatre dossiers fournis.
- [x] EvidenceStore valide, decisions citees, score explique et routage humain.
- [x] Protocole, mesures, limites, latence et estimation de cout dans le rapport public.
- [x] Support de soutenance de six minutes ci-dessous. Les deux membres doivent encore le repeter ensemble.
- [ ] Completer la copie privee du rapport avec les coordonnees de l'equipe. Verifier le destinataire et transmettre le dossier selon les instructions de l'organisateur.

## Format de demonstration

1. Presenter le dossier entrant.
2. Montrer les sorties des specialistes.
3. Montrer l'EvidenceStore et les identifiants de preuves.
4. Afficher la decision, les citations et le score de fraude.
5. Executer un cas degrade et expliquer le comportement attendu.

## Parcours de soutenance VeriClaim (6 minutes)

Le [PowerPoint](output/presentation/vericlaim-jury-demo.pptx) et le [script a deux voix](DEMO_REHEARSAL.md) accompagnent le parcours. Le script detaille les commandes, les citations a ouvrir et les relais entre les deux membres.

| Temps | Montrer et expliquer |
| --- | --- |
| 0:00-0:45 | Presenter les entrees synthetiques et le rapport public. Le formulaire, le devis et le contrat alimentent l'EvidenceStore. |
| 0:45-1:30 | Lancer la demonstration depuis le README. Montrer la couverture de 001 a 1 550 EUR et la clause d'exclusion C-02 de 004. |
| 1:30-3:30 | Ouvrir 002 dans une nouvelle session v8. Televerser le devis degrade et confirmer la page 1. Montrer que seul le blocage devis disparait. Ouvrir la photo citee, simuler une inspection, puis montrer la decision de 3 700 EUR et les citations du devis, de la photo et de la note. |
| 3:30-4:15 | Montrer dans 003 les signaux provenant du meme devis. Le montant reste provisoire tant que le lien avec l'accident est incertain. Une confirmation d'accident anterieur declenche une demande de devis actuel. |
| 4:15-4:45 | Ouvrir P21 dans **Fresh photo holdout** pour montrer l'escalade inutile et les deux images d'origine. Puis ouvrir P21 dans **Photo registration retest** pour montrer la decision corrigee. |
| 4:45-5:30 | Montrer les quatre scenarios fournis, les contrastes de 5/6 a 6/6 sur les memes cas, puis les photos P01–P24. Annoncer 13/24 pour v8 et 18/24 pour v9 sur le jeu frais, puis 24/24 pour v10 sur le retest. |
| 5:30-6:00 | Expliquer les limites. La confirmation a ete simulee. Le temps et l'exactitude des gestionnaires, la fraude reelle et la verification independante des dommages restent hors evaluation. |

Les commandes et le fichier de demonstration sont dans le [README](README.md). Le [rapport public](output/pdf/vericlaim-results.pdf) et le [protocole d'evaluation](data/synthetic-dataset/CONTRAST_EVALUATION.md) donnent les chiffres et hypotheses de cout. Avant l'envoi, verifier la liste des membres et roles avec l'equipe, garder les coordonnees privees hors du fork public, et confirmer la branche ou le lien demande par l'organisateur.

## Fiche de verification pour le jury

Utiliser le [bareme sur 100](EVALUATION.md) et ses [ancres de notation](EVALUATOR_GUIDE.md). Voici les preuves qu'un juré peut reproduire ainsi que les limites qui comptent pour la note.

| Critere | Points possibles | Verification | Limite de la preuve |
| --- | ---: | --- | --- |
| Fonctionnement | 25 | Executer le demo, les tests et les quatre cas. Rejouer 002 et 003. | Le portail de revue est limite aux cas synthetiques 002 et 003. |
| Multimodalite | 20 | Reouvrir le formulaire, le PDF et la photo depuis une decision. Comparer la zone declaree avec la vue. | Les zones photo viennent d'annotations. Aucune mesure de detection sur de vraies photos. |
| Fraude et decision | 15 | Inspecter 003, P21 et un recadrage rate. Suivre les signaux et les demandes de revue. | Les labels mesurent le routage, sans cas de fraude reelle ni adjudication externe. |
| Evaluation | 15 | Comparer les jeux verrouilles, les contrastes, les erreurs et les retests. Regenerer les mesures sur la machine de soutenance. | Les labels sont rediges par l'equipe. V10 a ete ajuste apres observation de P01–P24. |
| Tracabilite | 10 | Reouvrir et lire une citation choisie par le jury. Tester l'arbitre avec l'archive indisponible. | Une citation resolue prouve l'accessibilite de la source. Le soutien de la conclusion se verifie en lisant la source. |
| Code et documentation | 10 | Lancer les tests dans un clone propre. Verifier les contrats, locks et rapports. | Le traitement parallele documente porte sur les dossiers independants. L'historique photo utilise un ordre de soumission. |
| Presentation | 5 | Suivre le parcours chronometre et demander a un juré de reproduire une action. | A valider lors de la soutenance. |

Le dossier vise **Avancé** selon le [sujet](BRIEF.md). Le jury attribue les points a partir des preuves ci-dessus. Les resultats synthetiques et la presence des composants ne suffisent pas a deduire une note.

## Questions de soutenance

- Quelle partie est deterministe et quelle partie est probabiliste ?
- Comment empechez-vous l'arbitre d'utiliser une piece brute ?
- Comment detectez-vous une citation inventee ?
- Quels cas doivent obligatoirement etre transmis a un humain ?
- Qu'avez-vous mesure, et quelles erreurs restent non mesurees ?

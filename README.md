# VeriClaim Hackathon

VeriClaim est un prototype de tri et d'arbitrage de sinistres d'assurance. Le systeme recoit un dossier de sinistre automobile et produit une decision traceable, un score de risque de fraude et un projet de lettre.

Ce depot est le kit de depart des equipes. Il contient le sujet, le perimetre recommande, les contrats d'echange, un dossier de demonstration et la grille d'evaluation.

## Demarrage rapide

1. Lire [BRIEF.md](BRIEF.md), puis choisir un niveau d'ambition.
2. Prendre connaissance du contrat [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json).
3. Executer la chaine sur [data/sample-claim](data/sample-claim/).
4. Mesurer le resultat avec [EVALUATION.md](EVALUATION.md).
5. Pour noter les equipes, suivre [EVALUATOR_GUIDE.md](EVALUATOR_GUIDE.md).
6. Completer [SUBMISSION.md](SUBMISSION.md) avant la soutenance.
7. Pour le workflow des branches et les acces directs, suivre [COLLABORATION.md](COLLABORATION.md).
8. Pour les resultats et metriques a fournir, suivre [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md).

## Travail demande aux equipes

Construire un prototype qui transforme un dossier de sinistre automobile en decision exploitable et verifiable.

Le prototype doit au minimum :

- recevoir et valider un dossier de sinistre ;
- analyser au moins deux modalites, par exemple formulaire + image ou formulaire + document ;
- produire des conclusions structurees dans l'EvidenceStore ;
- rechercher les clauses pertinentes du contrat et citer les preuves utilisees ;
- calculer un score de risque de fraude avec des signaux explicables ;
- prendre une decision ou orienter le dossier vers une revue humaine ;
- gerer au moins un fichier manquant, une information contradictoire ou une sortie invalide ;
- fournir une demonstration, des tests et des mesures ;
- documenter les choix techniques, les limites, la latence et le cout estime.

Les equipes peuvent choisir le niveau de base, intermediaire ou avance decrit dans [BRIEF.md](BRIEF.md). Elles doivent privilegier une chaine complete et mesuree plutot qu'une couverture superficielle de toutes les modalites.

## Dataset principal recommande

Le projet recommande **VehiDE** pour l'analyse des dommages automobiles. Il contient environ 13 945 photos haute resolution et plus de 32 000 instances annotees. La page du dataset indique une licence Apache 2.0. Les instructions de telechargement reproductibles sont dans [data/vehide/README.md](data/vehide/README.md).

Les images ne sont pas incluses dans GitHub en raison de leur taille ; chaque equipe les telecharge localement.

Le pack de cas synthetiques inclut aussi des declarations, polices, clauses de contrat et resultats attendus pour tester le flux complet : [data/synthetic-dataset/README.md](data/synthetic-dataset/README.md).



## Principes non negociables

- Les donnees de demonstration sont synthetiques : ne jamais deposer de donnees personnelles reelles.
- L'arbitre ne lit que l'EvidenceStore, jamais les pieces brutes.
- Toute affirmation de decision doit citer un `evidence_id` existant.
- Une sortie invalide doit etre rejetee explicitement et rester observable.
- Les secrets restent dans un fichier `.env` local et ne sont jamais commites.

## Structure

```text
BRIEF.md                 Sujet et objectifs
ARCHITECTURE.md          Architecture cible et flux de demo
DATASETS.md              Donnees autorisees et regles de confidentialite
EVALUATION.md            Mesures et grille de notation
SUBMISSION.md            Checklist de rendu des equipes
EVALUATOR_GUIDE.md       Procedure de notation commune
contracts/               Contrats JSON de l'interface entre agents
data/sample-claim/       Dossier synthetique de demonstration
data/synthetic-dataset/  Cas, polices et contrat synthetiques
data/vehide/             Instructions pour le dataset image principal
results/                 Decisions exportees (format RESULTS_EXPECTATIONS) et projets de lettres
src/vericlaim/           Prototype Python (intake, specialistes, controles, arbitre, revue, evaluation)
tests/                   Tests unitaires et d'integration
```

## Prototype local

Le prototype Python rejoue les quatre dossiers synthetiques et exporte les preuves, les decisions et les changements lors des reexamens. Les commandes suivantes s'executent dans PowerShell depuis la racine du depot, avec Python 3.10 ou plus recent.

### Installation

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-evaluation.txt
$env:PYTHONPATH = "src"
```

### Tests et demonstration

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m vericlaim.demo
```

La demonstration ecrit les decisions, les EvidenceStores et les comparaisons entre versions dans `data/raw/vericlaim-demo/assessments.json`. L'archive des documents originaux se trouve dans `data/raw/vericlaim-demo/documents/`.

### Suivre une citation

Dans `assessments.json`, choisir une decision et retrouver un identifiant de `decision.citations` dans `evidence_store.evidences` du meme instantane. `source_ref` indique la ligne du devis ou le champ JSON. `attributes.document_version` identifie le fichier archive. La commande suivante ouvre le devis cite par la decision initiale du dossier 001 et celui cite apres reexamen du dossier 002.

```powershell
@'
import json
from pathlib import Path
from vericlaim.intake.archive import DocumentArchive

root = Path("data/raw/vericlaim-demo")
cases = json.loads((root / "assessments.json").read_text(encoding="utf-8"))
archive = DocumentArchive(root / "documents")
for case_id, snapshot_number in (("CLM-SYN-001", 1), ("CLM-SYN-002", 2)):
    snapshot = cases[case_id][snapshot_number - 1]
    cited = set(snapshot["decision"]["citations"])
    fact = next(
        f for f in snapshot["evidence_store"]["evidences"]
        if f["evidence_id"] in cited and f["attributes"]["kind"] == "estimate_amount"
    )
    raw, locator = archive.reopen(fact)
    line = raw.decode("utf-8-sig").splitlines()[int(locator[1:]) - 1]
    print(f"{case_id} snapshot {snapshot_number}, {locator}: {line}")
'@ | .\.venv\Scripts\python.exe -
```

Le devis initial doit afficher `1850 EUR` et le devis de remplacement `4200 EUR`. Pour les details sur les versions et le reexamen, voir le [guide de revue](data/synthetic-dataset/REVIEW_REPLAY.md).

### Photos, versions du moteur et fichiers de resultats

Le specialiste photo (`intake/images.py`) lit chaque photo jointe : format, empreinte SHA-256, date de prise de vue EXIF, lisibilite, zones de dommages au format d'annotation VehiDE ou VIA (`<photo>.annotations.json`, ou tout detecteur branche via `analyzers`) et reutilisation d'une photo deja soumise avec un autre dossier. Les controles photo citent C-01, C-03 ou C-04 et l'arbitre ne lit toujours que l'EvidenceStore. Chaque decision enregistre le nom du moteur et l'empreinte de ses fichiers sources :

| Moteur | Contenu |
| --- | --- |
| `base` | Parcours d'origine (par defaut pour la demo, la revue et le laboratoire) |
| `narrative-review-v6` | Lecture des formats locaux et garde-fous narratifs |
| `image-evidence-v7` | v6 + photos (version gelee, premier essai) |
| `image-evidence-v8` | v7 avec un test de quasi-doublon calibre ; recommande pour les resultats |

```powershell
.\.venv\Scripts\python.exe -m vericlaim.demo --engine image-evidence-v8
.\.venv\Scripts\python.exe -m vericlaim.results            # results/example-decision.json, synthetic-cases.json, letters/
.\.venv\Scripts\python.exe -m vericlaim.image_holdout       # jeu photo verrouille I01-I24 (v6 contre v7)
.\.venv\Scripts\python.exe -m vericlaim.image_holdout_v8 --suite fresh      # jeu frais F01-F24 (v6, v7, v8)
.\.venv\Scripts\python.exe -m vericlaim.image_holdout_v8 --suite v7-retest  # retest de v8 sur I01-I24
.\.venv\Scripts\python.exe -m vericlaim.image_calibration   # calibration du seuil sur un jeu de developpement separe
```

Sur le jeu photo frais verrouille, v8 obtient **22/24**, sans escalade inutile, contre 15/24 pour le moteur sans photos et 17/24 pour v7. Les deux erreurs (recadrage de 1 %, dommage sur un autre axe) sont analysees dans les [resultats](data/synthetic-holdout-images-fresh/RESULTS.md). Les [projets de lettres](results/letters/) ne revelent jamais le routage fraude au client.

Pour comparer v8 au candidat v9 sur ces memes 24 cas, executer `python -m vericlaim.image_retest` puis ouvrir **Photo retest** dans Evaluation. La vue affiche les deux corrections, les regressions et les images archivees. Voir le [retest photo](data/synthetic-holdout-images-fresh/RESULTS.md#crop-and-photo-view-retest).

Pour evaluer v8 et v9 sur de nouveaux recadrages et angles, executer `python -m vericlaim.photo_holdout` et ouvrir **Fresh photo holdout** dans Evaluation. Les filtres affichent les revues manquees et les escalades inutiles. Voir les [resultats et le protocole](data/synthetic-holdout-photo-views/RESULTS.md).

Pour rejouer v8, v9 et v10 sur ces memes dossiers, executer `python -m vericlaim.registered_photo_retest` et ouvrir **Photo registration retest**. Voir la [fiche d'evaluation pour le jury](SUBMISSION.md#fiche-de-verification-pour-le-jury) avant la soutenance.

### Rapport PDF

Le [rapport de soumission](output/pdf/vericlaim-results.pdf) est regenere par `python -m vericlaim.report`, qui relance les tests, les jeux photo et l'export des resultats. Il couvre l'equipe, l'architecture, les donnees, les modeles, les modifications, le protocole, les metriques, les exemples d'erreurs, la fraude, le taux de revue, la latence, le cout, les limites et les ameliorations. Pour l'edition privee avec les noms et emails, copier `team.example.json` en `team.private.json` (ignore par git), le completer, puis executer `python -m vericlaim.report --team team.private.json`. Le fichier `output/pdf/vericlaim-report-private.pdf` reste hors du depot.

### Reexamen interactif

Pour essayer le parcours dans un navigateur, demarrer le serveur local puis ouvrir [VeriClaim Review](http://127.0.0.1:8765/). Pour le dossier 002, televerser le devis de remplacement fourni en [PDF](data/synthetic-dataset/uploads/repair-estimate-002.pdf) ou en [texte](data/synthetic-dataset/uploads/repair-estimate-002.txt). Le dossier 003 permet de signaler que le devis concerne un autre accident.

```powershell
.\.venv\Scripts\python.exe -m vericlaim.review serve
```

Les historiques et notes de revue sont ecrits dans `data/raw/vericlaim-review/`. Pour un devis scanne, le gestionnaire compare les champs OCR avec la page archivee, puis les confirme ou les corrige avant de relancer la decision. Voir le [guide de revue](data/synthetic-dataset/REVIEW_REPLAY.md) pour les actions CLI, les PDF et le format des citations. Voir le [rapport d'evaluation](data/synthetic-dataset/CONTRAST_EVALUATION.md) pour les contrastes, les essais OCR et leurs commandes.

Le [laboratoire de decision](http://127.0.0.1:8765/lab) permet a l'evaluateur de modifier un seul fait a la fois sur un dossier synthetique. Il peut reculer la date du devis d'un jour, ajouter un centime ou augmenter la franchise et comparer les decisions, les paiements et les preuves. Les deux versions passent par le moteur de decision. L'experience utilise un espace temporaire et conserve l'historique de revue.

Pour evaluer les regles gelees sur les 26 nouveaux cas synthetiques, executer `.\.venv\Scripts\python.exe -m vericlaim.holdout` depuis la racine du depot. Ajouter `--workers 4 --verify-parity` pour comparer le lot parallele a une execution sequentielle. Le [rapport du jeu reserve](data/synthetic-holdout/RESULTS.md) decrit les ecarts, les citations verifiees et le comportement en cas d'echec d'un worker.

### Tableau de bord d'evaluation

```powershell
.\.venv\Scripts\python.exe -m vericlaim.holdout --workers 4 --verify-parity --output data/raw/vericlaim-holdout-parallel
.\.venv\Scripts\python.exe -m vericlaim.review serve
```

Ouvrir [Evaluation](http://127.0.0.1:8765/evaluation) pour comparer les deux executions, filtrer les ecarts et ouvrir les preuves de chaque dossier. Par exemple, **Outcome misses** isole les cinq ecarts, puis **H14** affiche le montant attendu et le devis d'origine. Pour consulter un autre dossier de sortie, passer `--evaluation-output` a la commande `serve`.

Pour comparer les correctifs de lecture au moteur gele, generer le second lot avec `.\.venv\Scripts\python.exe -m vericlaim.holdout --workers 4 --verify-parity --parser locale-v2`, puis ouvrir **Parser comparison** dans Evaluation. Les rapports et archives restent dans des dossiers distincts.

Pour ajouter les refus automatiques fondes sur une limite de garantie claire, generer le lot avec `.\.venv\Scripts\python.exe -m vericlaim.holdout --workers 4 --verify-parity --parser locale-v2 --coverage-rule clear-exclusion-v3`, puis ouvrir **Coverage comparison**. Cette vue compare le lot avec les seuls correctifs de lecture au lot avec la regle de refus.

**Fresh holdout** compare les deux versions gelees sur 24 nouveaux dossiers synthetiques. Le filtre **Regressions** isole les nouvelles erreurs. Voir les [resultats et commandes](data/synthetic-holdout-fresh/RESULTS.md).

**Review safeguard retest** compare la version amelioree gelee au candidat qui renvoie les dates contestees et les contrats potentiellement incomplets a la revue. La vue **Fresh holdout** conserve la comparaison originale. Voir le [retest sur les memes cas](data/synthetic-holdout-fresh/RESULTS.md#safeguard-retest-on-the-same-cases).

**Exact-cent retest** montre H123 avant et apres le correctif qui accepte les zeros supplementaires sans arrondir les montants. Voir les [resultats et la commande](data/synthetic-holdout-fresh/RESULTS.md#exact-cent-retest).

**Unseen holdout** compare les versions gelees sur 24 autres dossiers. Les filtres **Regressions** et **Amount precision** isolent les refus prematures et les montants avec des chiffres non nuls au-dela des centimes. Voir les [resultats et commandes](data/synthetic-holdout-unseen/RESULTS.md).

**Unseen coverage retest** compare le candidat gele et le correctif de routage pour H204 et H205 sur ces memes dossiers. Voir les [resultats du retest](data/synthetic-holdout-unseen/RESULTS.md#coverage-safeguard-retest).

**Narrative holdout** compare les versions gelees sur 24 nouvelles formulations. Les filtres **Missed reviews** et **Unnecessary escalations** permettent de consulter la decision attendue et le formulaire archive. Voir les [resultats et commandes](data/synthetic-holdout-narratives/RESULTS.md).

**Narrative routing retest** compare le candidat gele au nouveau routage sur les memes 24 cas, avec les decisions modifiees et les regressions. Voir les [resultats du retest](data/synthetic-holdout-narratives/RESULTS.md#narrative-routing-retest).

### Parcours evaluateur depuis un etat vierge

L'ecran de revue local est limite aux dossiers synthetiques 002 et 003 fournis. Pour rejouer le dossier 002 sans reutiliser de revue precedente, lancer ces commandes apres l'installation. Windows OCR requiert PowerShell Windows, `pdftoppm` et le module de langue OCR en-US. La saisie manuelle depuis la page reste possible si le moteur est indisponible.

```powershell
$review = "data/raw/evaluator-002-$([guid]::NewGuid().ToString('N'))"
.\.venv\Scripts\python.exe -m vericlaim.review --output $review --ocr-engine windows serve
```

1. Ouvrir [le dossier 002](http://127.0.0.1:8765/?case=CLM-SYN-002). Le premier instantane demande un devis et ne propose aucun paiement.
2. Televerser le [devis scanne degrade](data/synthetic-dataset/uploads/repair-estimate-002-degraded.pdf). Le deuxieme instantane reste en revue, sans paiement.
3. Comparer les champs a la page archivee. Confirmer ou saisir la date `2026-11-21`, le montant `4200` et la devise `EUR`. Selectionner la page 1 pour chacun, puis cliquer sur **Confirm fields and reassess**.
4. Comparer les deux dernieres decisions affichees. Le troisieme instantane accorde automatiquement **3 700 EUR**. Dans **Decision citations**, ouvrir le devis cite pour le montant et verifier la page 1. Le fichier `review.json` du dossier de sortie conserve les trois instantanes.

### Reexamen de 002 avec le moteur photo v8

Pour rejouer le meme dossier avec le controle photo, utiliser un dossier de revue neuf :

```powershell
$review = "data/raw/evaluator-002-v8-$([guid]::NewGuid().ToString('N'))"
.\.venv\Scripts\python.exe -m vericlaim.review --output $review --engine image-evidence-v8 --ocr-engine windows serve
```

1. Ouvrir [002](http://127.0.0.1:8765/?case=CLM-SYN-002), televerser le [devis scanne](data/synthetic-dataset/uploads/repair-estimate-002-degraded.pdf) et confirmer les champs ci-dessus. Le devis est accepte, mais la photo conserve la revue humaine sans paiement.
2. Dans **Review the photo finding**, ouvrir l'image archivee. Pour simuler une inspection confirmant les dommages avant, laisser cette image selectionnee et saisir une note qui indique le constat. Cliquer sur **Confirm damage on inspection and reassess**.
3. Comparer la revue et la decision automatique de **3 700 EUR**. Les citations ouvrent l'image originale et la note d'inspection. Ce parcours utilise une inspection simulee. La photo conserve son constat d'origine.

## Services optionnels

Une implementation locale est acceptable. Les services suivants sont facultatifs : un fournisseur LLM, Supabase pour la persistance et Langfuse pour la tracabilite. Les equipes doivent documenter leurs choix et les limites de leur prototype.

## Licence des donnees

Chaque equipe doit verifier la licence des jeux de donnees externes utilises et l'indiquer dans sa presentation. Le dossier `data/sample-claim` est synthetique et fourni uniquement pour la demonstration.

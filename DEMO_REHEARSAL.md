# VeriClaim six-minute demo

The [brief](BRIEF.md#ce-qui-sera-demontre) requires a normal and an ambiguous or suspicious case, with evidence, a decision, a fraud score, and known limits. The [evaluator guide](EVALUATOR_GUIDE.md) assigns up to five points to the presentation and includes a common four-case test. The deck opens with 001, then uses 002 and P21 for the live walkthrough. The other supplied cases are available in the CLI output.

A recorded six-minute version is in [output/presentation/vericlaim-jury-demo.mp4](output/presentation/vericlaim-jury-demo.mp4). It is captured from the local app and terminal, with presenter captions instead of voice. OCR had no proposal on the recording machine, so the 002 fields were entered by hand. The recording scripts are in `scripts/demo_video/`.

Open the [six-slide PowerPoint](output/presentation/vericlaim-jury-demo.pptx) in Presenter View. Presenter A handles the architecture and P21. Presenter B drives the 002 replay and presents the evaluation. Both close. Swap the roles if useful.

## Prepare before the timer

From a clean checkout of the squad branch, follow the [README installation](README.md#installation), then run these commands in the same PowerShell session. Generate the reports before speaking.

```powershell
.\.venv\Scripts\python.exe -m vericlaim.demo
.\.venv\Scripts\python.exe -m vericlaim.photo_holdout
.\.venv\Scripts\python.exe -m vericlaim.registered_photo_retest
$review = "data/raw/jury-002-$([guid]::NewGuid().ToString('N'))"
.\.venv\Scripts\python.exe -m vericlaim.review --output $review --engine image-evidence-v8 --ocr-engine windows serve
```

- Keep the CLI output visible on 001. Use the [README citation snippet](README.md#suivre-une-citation) to pre-open its original estimate line.
- Open [002 at snapshot 1](http://127.0.0.1:8765/?case=CLM-SYN-002), [P21 in the fresh holdout](http://127.0.0.1:8765/evaluation?comparison=photos-fresh&show=unnecessary-escalations&case=P21#case), and [P21 in the v10 retest](http://127.0.0.1:8765/evaluation?comparison=photos-registered&case=P21#case).
- Queue the [degraded synthetic scan](data/synthetic-dataset/uploads/repair-estimate-002-degraded.pdf) in the file picker. OCR proposals can be corrected or entered manually. Start each rehearsal with a new review output directory.

## Speaking parts and live cues

| Time | Speaker | Show |
| --- | --- | --- |
| 0:00–0:30 | A | Slide 1 and the problem |
| 0:30–1:20 | A | Slide 2 and normal case 001 |
| 1:20–3:35 | B | Slide 3 and live 002 replay |
| 3:35–4:35 | A | Slide 4 and both P21 dashboard views |
| 4:35–5:30 | B | Slide 5 and the two evaluation scopes |
| 5:30–6:00 | A and B | Slide 6, limits and citation invitation |

**A, 0:00–0:30.** “A claims handler needs to know why a case can move forward and which evidence still needs review. VeriClaim records each fact with a source and builds the decision from a validated EvidenceStore. We’ll start with a normal claim, then replay one where new evidence changes the decision.”

**A, 0:30–1:20.** “Case 001 is covered automatically for €1,550. The archived estimate says €1,850 and the policy deductible is €300. The decision cites collision clause C-01 and deductible clause C-05. The review score is zero. Intake sees the original files. The arbiter sees the validated facts and the clause checks. The batch runner can process independent claims in parallel. Now we’ll change one piece of evidence and see what remains open.”

**B, 1:20–3:35.** “002 starts in human review. The estimate is missing and there’s a photo finding. I’ll upload the degraded scan, open the archived page, and confirm what it says.” Enter `2026-11-21`, `4200`, and `EUR` against page 1. Leave the optional damage area empty. “The estimate request has cleared. The photo still needs follow-up, so the case remains in review and there’s no payout.” Open the archived image. Select it and record `Simulated inspection confirmed front bumper damage.` “This is a simulated inspection. The replay keeps the previous decision and now shows €3,700. The decision cites the archived estimate, photo, and inspection note.” Open the note from **Decision citations**.

**A, 3:35–4:35.** “P21 was drawn independently, but it has a similar front view and palette to P01. The frozen v9 dashboard shows the false reuse flag and the score. Here are the two archived images.” Switch to the retest. “V10 compares aligned image detail and clears the P21 match. The decision returns to automatic coverage. A review flag asks a person to verify evidence.”

**B, 4:35–5:30.** “On the fresh 24-case synthetic suite, the labels were locked first. Frozen v8 agreed with 13 labels, and frozen v9 with 18. V9 still missed five reviews and escalated one case unnecessarily.” Pause and point to the right side of the slide. “We used those errors to develop v10, then ran it again on the same cases. That retest matched 24 of 24. V10’s performance on fresh cases remains unmeasured.”

**A, 5:30–5:45.** “The images are synthetic drawings with authored damage annotations. The tests measure decision and review routing. Real-vehicle damage detection and accident causation remain outside the tested scope.”

**B, 5:45–6:00.** “The inspection and confirmation were simulated. Reviewer effort and accuracy remain unmeasured. Pick a citation and we can open the exact source together.”

## If a live step stalls

- If OCR returns no proposal, enter the fields from page 1 and keep the live replay.
- If the reviewer is unavailable, use slide 3 for the sequence and the completed rehearsal history as a separate fallback. Label it as a previous run.
- If the photo dashboard is unavailable, use the two archived fixture images on slide 4 and the distinct results on slide 5. Keep the presentation moving at the next handoff.

## Technical rehearsal record

The walkthrough ran from a new temporary clone at `609b173` with dependencies installed from the README. Setup, the official demo, both photo runners, and the v8 reviewer ran locally. In 002, the four snapshots had 2, 2, 1, then 0 review requests, with payout only on the final snapshot. The archived PDF, image, and inspection note reopened. The P21 views reopened their original image pairs and showed v9’s false escalation, v10’s corrected route, and the separate 18/24 fresh and 24/24 retest scores. This verified the software path. The two presenters should run the spoken timing together.

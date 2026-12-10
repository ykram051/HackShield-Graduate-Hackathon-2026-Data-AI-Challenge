// Build output/presentation/vericlaim-jury-demo.pptx (6 slides, same order and timing as DEMO_REHEARSAL.md).
// Usage: node scripts/build_jury_deck.js   (needs pptxgenjs, react, react-dom, react-icons, sharp)
const path = require("path");
const pptxgen = require("pptxgenjs");
const React = require("react");
const ReactDOMServer = require("react-dom/server");
const sharp = require("sharp");
const fa = require("react-icons/fa");

const ROOT = path.resolve(__dirname, "..");
const ASSETS = path.join(ROOT, "output", "presentation", "assets");
const OUT = path.join(ROOT, "output", "presentation", "vericlaim-jury-demo.pptx");

const NAVY = "0E2233", INK = "1B2B3A", MUTED = "5E6B78", LINE = "D6DDE4", TINT = "EEF3F6", WHITE = "FFFFFF";
const TEAL = "0F7B6C", TEAL_SOFT = "E3F2EF", AMBER = "B45309", AMBER_SOFT = "FDF1E2", RED = "B42318", RED_SOFT = "FBE9E7";
const HEAD = "Calibri", BODY = "Calibri";

async function icon(Comp, color, size = 256) {
  const svg = ReactDOMServer.renderToStaticMarkup(React.createElement(Comp, { color: "#" + color, size: String(size) }));
  const png = await sharp(Buffer.from(svg)).png().toBuffer();
  return "image/png;base64," + png.toString("base64");
}

function notes(slide, lines) { slide.addNotes(lines.join("\n")); }

function title(slide, text, sub) {
  slide.addText(text, { x: 0.55, y: 0.35, w: 8.9, h: 0.6, fontFace: HEAD, fontSize: 28, bold: true, color: INK, margin: 0, isTextBox: true });
  if (sub) slide.addText(sub, { x: 0.55, y: 0.95, w: 8.9, h: 0.35, fontFace: BODY, fontSize: 14, color: MUTED, margin: 0, isTextBox: true });
}

function source(slide, text) {
  slide.addText(text, { x: 0.55, y: 5.2, w: 7.6, h: 0.25, fontFace: BODY, fontSize: 9, color: MUTED, margin: 0, isTextBox: true });
}

function pageNo(slide, n) {
  slide.addText(`${n} / 6`, { x: 8.75, y: 5.2, w: 0.7, h: 0.25, fontFace: BODY, fontSize: 9, color: MUTED, align: "right", margin: 0, isTextBox: true });
}

function badge(slide, x, y, w, text, fill, color) {
  slide.addShape("roundRect", { x, y, w, h: 0.34, fill: { color: fill }, line: { color: fill }, rectRadius: 0.08 });
  slide.addText(text, { x, y, w, h: 0.34, fontFace: BODY, fontSize: 12, bold: true, color, align: "center", valign: "middle", margin: 0, isTextBox: true });
}

async function main() {
  const pres = new pptxgen();
  pres.layout = "LAYOUT_16x9";
  pres.title = "VeriClaim - jury demo";
  pres.author = "Two Much Data";
  pres.theme = { headFontFace: HEAD, bodyFontFace: BODY };

  const ic = {
    form: await icon(fa.FaFileAlt, TEAL), store: await icon(fa.FaDatabase, TEAL), book: await icon(fa.FaBalanceScale, TEAL),
    gavel: await icon(fa.FaGavel, WHITE), check: await icon(fa.FaCheckCircle, TEAL), flask: await icon(fa.FaFlask, AMBER),
    warn: await icon(fa.FaExclamationTriangle, RED), search: await icon(fa.FaSearch, WHITE), arrow: await icon(fa.FaArrowRight, MUTED),
    shield: await icon(fa.FaShieldAlt, "7FD1C2"),
  };

  // ---------------------------------------------------------------- 1. cover
  let s = pres.addSlide();
  s.background = { color: NAVY };
  s.addImage({ path: path.join(ASSETS, "f01-cover.jpg"), x: 5.6, y: 0, w: 4.4, h: 5.625, sizing: { type: "cover", w: 4.4, h: 5.625 } });
    s.addImage({ data: ic.shield, x: 0.6, y: 0.75, w: 0.5, h: 0.5 });
  s.addText("VeriClaim", { x: 0.6, y: 1.45, w: 4.6, h: 0.9, fontFace: HEAD, fontSize: 48, bold: true, color: WHITE, margin: 0, isTextBox: true });
  s.addText("Traceable motor claim decisions", { x: 0.6, y: 2.35, w: 4.6, h: 0.45, fontFace: BODY, fontSize: 20, color: "CFE3EE", margin: 0, isTextBox: true });
  s.addText("Every conclusion cites the exact source a reviewer can reopen.", { x: 0.6, y: 2.95, w: 4.4, h: 0.7, fontFace: BODY, fontSize: 14, italic: true, color: "9FB6C6", margin: 0, isTextBox: true });
  const tags = ["Form", "Estimate PDF + OCR", "Photos", "Policy clauses"];
  let tx = 0.6;
  tags.forEach((t) => {
    const w = 0.2 + t.length * 0.075;
    s.addShape("roundRect", { x: tx, y: 3.95, w, h: 0.32, fill: { color: "1D3A50" }, line: { color: "2D5470" }, rectRadius: 0.08 });
    s.addText(t, { x: tx, y: 3.95, w, h: 0.32, fontFace: BODY, fontSize: 10, color: "DDEBF3", align: "center", valign: "middle", margin: 0, isTextBox: true });
    tx += w + 0.08;
  });
  s.addText("Two Much Data  |  HackShield Graduate Hackathon 2026  |  Data & AI track", { x: 0.6, y: 4.95, w: 4.6, h: 0.3, fontFace: BODY, fontSize: 10, color: "9FB6C6", margin: 0, isTextBox: true });
  notes(s, ["Presenter A, 0:00–0:30. Introduce the problem: a claims handler needs to know which evidence still blocks a decision.",
    "Say: We’ll show a normal claim, then reopen the specific evidence that changes a decision.", "",
    "Sources", "BRIEF.md, Ce qui sera demontre", "Cover illustration: generated fixture F01 (synthetic photo evaluation)."]);

  // ---------------------------------------------------------------- 2. normal case 001
  s = pres.addSlide();
  s.background = { color: WHITE };
  title(s, "A decision the jury can verify", "Normal case 001, decided from a validated EvidenceStore");
  // equation
  const eq = [["€1,850", "Archived repair estimate", INK], ["€300", "Policy deductible (C-05)", INK], ["€1,550", "Automatic coverage (C-01)", TEAL]];
  const ex = [0.55, 3.55, 6.55];
  eq.forEach(([v, l, c], i) => {
    s.addShape("roundRect", { x: ex[i], y: 1.55, w: 2.75, h: 1.35, fill: { color: i === 2 ? TEAL_SOFT : TINT }, line: { color: i === 2 ? TEAL_SOFT : TINT }, rectRadius: 0.1 });
    s.addText(v, { x: ex[i] + 0.25, y: 1.7, w: 2.3, h: 0.7, fontFace: HEAD, fontSize: 36, bold: true, color: c, margin: 0, isTextBox: true });
    s.addText(l, { x: ex[i] + 0.25, y: 2.4, w: 2.4, h: 0.35, fontFace: BODY, fontSize: 12, color: MUTED, margin: 0, isTextBox: true });
  });
  s.addText("−", { x: 3.3, y: 1.9, w: 0.25, h: 0.6, fontFace: HEAD, fontSize: 30, bold: true, color: MUTED, align: "center", margin: 0, isTextBox: true });
  s.addText("=", { x: 6.3, y: 1.9, w: 0.25, h: 0.6, fontFace: HEAD, fontSize: 30, bold: true, color: MUTED, align: "center", margin: 0, isTextBox: true });
  // pipeline
  const steps = [[ic.form, "Intake", "records each fact\nwith its source"], [ic.store, "EvidenceStore", "validated schema,\narchived originals"],
    [ic.book, "Clause checks", "C-01 to C-05,\neach cites evidence"], [ic.gavel, "Blind arbiter", "reads the store only,\nrejects bad citations"]];
  const px = [0.55, 2.85, 5.15, 7.45];
  steps.forEach(([img, h, d], i) => {
    const last = i === 3;
    s.addShape("ellipse", { x: px[i], y: 3.45, w: 0.62, h: 0.62, fill: { color: last ? TEAL : TEAL_SOFT }, line: { color: last ? TEAL : TEAL_SOFT } });
    s.addImage({ data: img, x: px[i] + 0.16, y: 3.61, w: 0.3, h: 0.3 });
    s.addText(h, { x: px[i] + 0.75, y: 3.4, w: 1.35, h: 0.32, fontFace: BODY, fontSize: 13, bold: true, color: INK, margin: 0, isTextBox: true });
    s.addText(d, { x: px[i] + 0.75, y: 3.72, w: 1.4, h: 0.55, fontFace: BODY, fontSize: 10.5, color: MUTED, margin: 0, isTextBox: true });
    if (!last) s.addImage({ data: ic.arrow, x: px[i] + 2.08, y: 3.66, w: 0.18, h: 0.18 });
  });
  s.addText("Independent claims run in parallel in the batch runner; results match a one-by-one run.", { x: 0.55, y: 4.6, w: 8.9, h: 0.3, fontFace: BODY, fontSize: 12, italic: true, color: MUTED, margin: 0, isTextBox: true });
  source(s, "Source: supplied synthetic case 001 and VeriClaim architecture"); pageNo(s, 2);
  notes(s, ["Presenter A, 0:30–1:20. Show the local CLI result for 001. Point to the archived €1,850 estimate and the €300 deductible.",
    "Explain the boundary: raw files are accessible to intake and reviewer lookup. Independent claims run in parallel in the batch runner.",
    "Hand off: Let’s change one piece of evidence and see which request is still open.", "",
    "Sources", "data/synthetic-dataset and RESULTS_EXPECTATIONS.md", "README.md, Suivre une citation"]);

  // ---------------------------------------------------------------- 3. 002 replay
  s = pres.addSlide();
  s.background = { color: WHITE };
  title(s, "002 clears one blocker at a time", "Live replay with the v8 reviewer: new evidence, same rules, a new cited decision");
  const rows = [
    ["1", "Missing estimate", "Human review", AMBER_SOFT, AMBER, "Estimate and photo both require follow-up"],
    ["2", "Degraded scan confirmed", "Human review", AMBER_SOFT, AMBER, "Estimate request clears; the photo finding still blocks payout"],
    ["3", "Inspection recorded", "Covered €3,700", TEAL_SOFT, TEAL, "€4,200 estimate − €300 deductible; cites the scan, photo and note"],
  ];
  s.addShape("line", { x: 0.86, y: 1.85, w: 0, h: 2.5, line: { color: LINE, width: 2 } });
  rows.forEach(([n, ev, st, fill, col, why], i) => {
    const y = 1.55 + i * 1.15;
    s.addShape("ellipse", { x: 0.6, y, w: 0.52, h: 0.52, fill: { color: i === 2 ? TEAL : NAVY }, line: { color: i === 2 ? TEAL : NAVY } });
    s.addText(n, { x: 0.6, y, w: 0.52, h: 0.52, fontFace: HEAD, fontSize: 16, bold: true, color: WHITE, align: "center", valign: "middle", margin: 0, isTextBox: true });
    s.addShape("roundRect", { x: 1.35, y: y - 0.12, w: 8.1, h: 0.8, fill: { color: i === 2 ? TEAL_SOFT : TINT }, line: { color: i === 2 ? TEAL_SOFT : TINT }, rectRadius: 0.08 });
    s.addText("Snapshot " + n, { x: 1.55, y: y - 0.05, w: 2.6, h: 0.25, fontFace: BODY, fontSize: 10, color: MUTED, margin: 0, isTextBox: true });
    s.addText(ev, { x: 1.55, y: y + 0.2, w: 2.6, h: 0.35, fontFace: BODY, fontSize: 15, bold: true, color: INK, margin: 0, isTextBox: true });
    badge(s, 4.25, y + 0.09, 1.55, st, i === 2 ? WHITE : fill, col);
    s.addText(why, { x: 6.0, y: y - 0.05, w: 3.3, h: 0.66, fontFace: BODY, fontSize: 11.5, color: INK, valign: "middle", margin: 0, isTextBox: true });
  });
  s.addText("Inspection and field confirmation are simulated in the demo.", { x: 0.55, y: 4.85, w: 8.9, h: 0.28, fontFace: BODY, fontSize: 11, italic: true, color: MUTED, margin: 0, isTextBox: true });
  source(s, "Source: supplied synthetic case 002 and v8 reviewer history"); pageNo(s, 3);
  notes(s, ["Presenter B, 1:20–3:35. Switch to the fresh 002 review tab. Upload repair-estimate-002-degraded.pdf and reopen page 1.",
    "Confirm date 2026-11-21, amount 4200 and EUR. Show the estimate request clears, the photo request persists, and payment is still absent.",
    "Open the archived front image. Enter: Simulated inspection confirmed front bumper damage. Confirm the inspection and reassess.",
    "Show €3,700 and reopen the archived note or photo from Decision citations. Say the inspection and field confirmation were simulated.", "",
    "Sources", "README.md, Reexamen de 002 avec le moteur photo v8", "data/synthetic-dataset/REVIEW_REPLAY.md"]);

  // ---------------------------------------------------------------- 4. P21
  s = pres.addSlide();
  s.background = { color: WHITE };
  title(s, "P21 shows the cost of a false match", "Two independently drawn photos with a similar view and palette");
  s.addImage({ path: path.join(ASSETS, "p01.jpg"), x: 0.55, y: 1.5, w: 2.85, h: 1.9 });
  s.addImage({ path: path.join(ASSETS, "p21.jpg"), x: 3.6, y: 1.5, w: 2.85, h: 1.9 });
  s.addText("P01, earlier claim", { x: 0.55, y: 3.45, w: 2.85, h: 0.28, fontFace: BODY, fontSize: 11, bold: true, color: INK, margin: 0, isTextBox: true });
  s.addText("P21, independent photo", { x: 3.6, y: 3.45, w: 2.85, h: 0.28, fontFace: BODY, fontSize: 11, bold: true, color: INK, margin: 0, isTextBox: true });
  s.addShape("roundRect", { x: 6.75, y: 1.5, w: 2.7, h: 1.0, fill: { color: RED_SOFT }, line: { color: RED_SOFT }, rectRadius: 0.08 });
  s.addText("Frozen v9", { x: 6.95, y: 1.58, w: 2.3, h: 0.28, fontFace: BODY, fontSize: 11, color: MUTED, margin: 0, isTextBox: true });
  s.addText("Fraud review", { x: 6.95, y: 1.86, w: 2.3, h: 0.45, fontFace: HEAD, fontSize: 20, bold: true, color: RED, margin: 0, isTextBox: true });
  s.addShape("roundRect", { x: 6.75, y: 2.75, w: 2.7, h: 1.0, fill: { color: TEAL_SOFT }, line: { color: TEAL_SOFT }, rectRadius: 0.08 });
  s.addText("V10 retest", { x: 6.95, y: 2.83, w: 2.3, h: 0.28, fontFace: BODY, fontSize: 11, color: MUTED, margin: 0, isTextBox: true });
  s.addText("Automatic cover", { x: 6.95, y: 3.11, w: 2.3, h: 0.45, fontFace: HEAD, fontSize: 20, bold: true, color: TEAL, margin: 0, isTextBox: true });
  s.addShape("roundRect", { x: 0.55, y: 4.05, w: 8.9, h: 0.85, fill: { color: TINT }, line: { color: TINT }, rectRadius: 0.08 });
  s.addImage({ data: await icon(fa.FaSearch, NAVY), x: 0.75, y: 4.3, w: 0.32, h: 0.32 });
  s.addText([{ text: "What changed: ", options: { bold: true } },
    { text: "v10 confirms a reuse match on aligned image detail, not on overall look. A fraud review is a request to verify a signal, never a decline." }],
    { x: 1.25, y: 4.1, w: 8.05, h: 0.75, fontFace: BODY, fontSize: 12.5, color: INK, valign: "middle", margin: 0, isTextBox: true });
  source(s, "Source: locked photo suite P01–P24, case P21 and the P01 comparison image"); pageNo(s, 4);
  notes(s, ["Presenter A, 3:35–4:35. Open the fresh holdout P21 detail and both archived images. Show the review score and the locked reference.",
    "Switch to the v10 retest for P21. Explain that the candidate confirms a match using aligned image detail. The P21 match clears and the policy permits automatic coverage.",
    "Say: a fraud review is a request to verify a signal. The photo pair is synthetic.", "",
    "Sources", "data/synthetic-holdout-photo-views/RESULTS.md, P21 and Registered-photo retest", "Generated P01 and P21 fixtures from the locked suite."]);

  // ---------------------------------------------------------------- 5. evaluation
  s = pres.addSlide();
  s.background = { color: WHITE };
  title(s, "Fresh holdout and retest", "24 synthetic photo cases, labels committed before any frozen engine ran");
  s.addChart(pres.charts.BAR, [{ name: "Cases matching the label", labels: ["v8 (frozen)", "v9 (frozen)", "v10 (retest)"], values: [13, 18, 24] }], {
    x: 0.45, y: 1.45, w: 5.0, h: 3.45, barDir: "col", chartColors: ["9FB2C1", "2F5D7C", TEAL], varyColors: true,
    showValue: true, dataLabelPosition: "outEnd", dataLabelColor: INK, dataLabelFontSize: 14, dataLabelFontBold: true, dataLabelFontFace: BODY,
    valAxisMinVal: 0, valAxisMaxVal: 24, valAxisMajorUnit: 6, valAxisLabelColor: MUTED, valAxisLabelFontSize: 10, valAxisLabelFontFace: BODY,
    catAxisLabelColor: INK, catAxisLabelFontSize: 12, catAxisLabelFontFace: BODY, valGridLine: { color: LINE, size: 0.5 }, catGridLine: { style: "none" },
    showLegend: false, showTitle: true, title: "Cases matching the label (of 24)", titleFontSize: 12, titleColor: MUTED, titleFontFace: BODY,
  });
  const cards = [
    ["Fresh holdout", "18/24", "Frozen v9: 5 missed reviews, 1 unnecessary escalation. Frozen v8 matched 13/24.", NAVY, TINT],
    ["Retest on the same cases", "24/24", "V10, built after reviewing those failures: 0 missed reviews, 0 unnecessary escalations. Not yet measured on new cases.", TEAL, TEAL_SOFT],
  ];
  cards.forEach(([h, big, d, col, fill], i) => {
    const y = 1.5 + i * 1.75;
    s.addShape("roundRect", { x: 5.75, y, w: 3.7, h: 1.55, fill: { color: fill }, line: { color: fill }, rectRadius: 0.08 });
    s.addText(h, { x: 5.95, y: y + 0.1, w: 2.0, h: 0.3, fontFace: BODY, fontSize: 12, bold: true, color: INK, margin: 0, isTextBox: true });
    s.addText(big, { x: 7.75, y: y + 0.02, w: 1.55, h: 0.5, fontFace: HEAD, fontSize: 26, bold: true, color: col, align: "right", margin: 0, isTextBox: true });
    s.addText(d, { x: 5.95, y: y + 0.55, w: 3.35, h: 0.92, fontFace: BODY, fontSize: 11, color: INK, margin: 0, isTextBox: true });
  });
  source(s, "Source: fresh photo holdout and registered-photo retest (data/synthetic-holdout-photo-views)"); pageNo(s, 5);
  notes(s, ["Presenter B, 4:35–5:30. Read the left side first: frozen v8 13/24 and frozen v9 18/24 on fresh cases.",
    "Then read the right side: v10 was developed after looking at these failures and matched 24/24 on the same cases.",
    "If asked, show the original missed-review and escalation filters. The retest has zero regressions.", "",
    "Sources", "data/synthetic-holdout-photo-views/RESULTS.md", "Public submission report, Crop and camera-view evaluation"]);

  // ---------------------------------------------------------------- 6. limits + call to action
  s = pres.addSlide();
  s.background = { color: NAVY };
  s.addText("What the evidence supports", { x: 0.55, y: 0.35, w: 8.9, h: 0.6, fontFace: HEAD, fontSize: 28, bold: true, color: WHITE, margin: 0, isTextBox: true });
  const lim = [
    [ic.check, "Verified in the demo", "A reviewer reopens any cited source and replays the decision.", TEAL_SOFT],
    [ic.flask, "Measured on synthetic cases", "Locked holdouts test routing agreement and expose the errors.", AMBER_SOFT],
    [ic.warn, "Outside the tested scope", "Real damage detection, accident causation and reviewer accuracy.", RED_SOFT],
  ];
  lim.forEach(([img, h, d, fill], i) => {
    const x = 0.55 + i * 3.02;
    s.addShape("roundRect", { x, y: 1.3, w: 2.84, h: 2.25, fill: { color: WHITE }, line: { color: WHITE }, rectRadius: 0.1 });
    s.addShape("ellipse", { x: x + 0.25, y: 1.5, w: 0.66, h: 0.66, fill: { color: fill }, line: { color: fill } });
    s.addImage({ data: img, x: x + 0.42, y: 1.67, w: 0.32, h: 0.32 });
    s.addText(h, { x: x + 0.25, y: 2.3, w: 2.4, h: 0.35, fontFace: BODY, fontSize: 14, bold: true, color: INK, margin: 0, isTextBox: true });
    s.addText(d, { x: x + 0.25, y: 2.68, w: 2.4, h: 0.75, fontFace: BODY, fontSize: 12, color: MUTED, margin: 0, isTextBox: true });
  });
  s.addShape("roundRect", { x: 0.55, y: 3.95, w: 8.9, h: 0.85, fill: { color: "1D3A50" }, line: { color: "2D5470" }, rectRadius: 0.1 });
  s.addImage({ data: ic.search, x: 0.8, y: 4.2, w: 0.34, h: 0.34 });
  s.addText("Pick any citation: we open the exact source together.", { x: 1.35, y: 3.95, w: 7.9, h: 0.85, fontFace: HEAD, fontSize: 20, bold: true, color: WHITE, valign: "middle", margin: 0, isTextBox: true });
  s.addText("Source: public submission report and evaluator guide", { x: 0.55, y: 5.2, w: 7.6, h: 0.25, fontFace: BODY, fontSize: 9, color: "9FB6C6", margin: 0, isTextBox: true });
  s.addText("6 / 6", { x: 8.75, y: 5.2, w: 0.7, h: 0.25, fontFace: BODY, fontSize: 9, color: "9FB6C6", align: "right", margin: 0, isTextBox: true });
  notes(s, ["Presenters A and B, 5:30–6:00. A states the limits: photos use authored annotations and fraud labels measure routing.",
    "B invites the jury to pick one citation to reopen. End at 6:00.", "",
    "Sources", "output/pdf/vericlaim-results.pdf, limitations", "EVALUATOR_GUIDE.md, Verification de la tracabilite"]);

  await pres.writeFile({ fileName: OUT });
  console.log(OUT);
}

main().catch((e) => { console.error(e); process.exit(1); });

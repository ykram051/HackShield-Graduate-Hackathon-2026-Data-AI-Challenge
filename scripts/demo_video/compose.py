import json, os, subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

V = Path("/tmp/vid"); OUT = V / "out"; OUT.mkdir(exist_ok=True)
SL = "/tmp/deckwork/hd-{}.png"
F = ImageFont.truetype("/usr/share/fonts/truetype/fira/FiraSans-Regular.ttf", 34) if os.path.exists("/usr/share/fonts/truetype/fira/FiraSans-Regular.ttf") else None
FB = None
import glob
def font(style, size):
    cands = [f for f in glob.glob("/usr/share/fonts/**/FiraSans-%s.*tf" % style, recursive=True)]
    return ImageFont.truetype(cands[0] if cands else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size)
F, FB, FS = font("Regular", 34), font("SemiBold", 28), font("Regular", 22)

def wrap(text, width):
    words, lines, cur = text.split(), [], ""
    d = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=F) > width and cur:
            lines.append(cur); cur = w
        else:
            cur = t
    return lines + [cur]

cache = {}
def bar(speaker, text):
    key = (speaker, text)
    if key in cache: return cache[key]
    im = Image.new("RGB", (1920, 120), "#0e2233"); d = ImageDraw.Draw(im)
    col = {"A": "#0f7b6c", "B": "#b45309", "A + B": "#2f5d7c"}[speaker]
    label = "Presenter " + speaker if speaker != "A + B" else "Presenters A + B"
    lw = d.textlength(label, font=FB) + 36
    d.rounded_rectangle([40, 38, 40 + lw, 82], 10, fill=col)
    d.text((40 + lw / 2, 60), label, font=FB, fill="white", anchor="mm")
    lines = wrap(text, 1920 - lw - 120)
    y = 60 - (len(lines) - 1) * 21
    for i, l in enumerate(lines[:2]):
        d.text((lw + 80, y + i * 42), l, font=F, fill="white", anchor="lm")
    cache[key] = im
    return im

def content(path):
    im = Image.open(path).convert("RGB")
    if im.size[0] / im.size[1] > 1.9:  # recordings are 1920x960
        return im.resize((1920, 960))
    canvas = Image.new("RGB", (1920, 960), "#0b1220")  # slides 16:9 -> fit height
    s = im.resize((1707, 960)); canvas.paste(s, (106, 0)); return canvas

def caption_at(caps, t):
    cur = caps[0]
    for c in caps:
        if c[0] <= t: cur = c
    return cur[1], cur[2]

def render(name, items, caps):
    """items: [(image_path, seconds)]; caps: [(start, speaker, text)] in segment time."""
    folder = OUT / name; folder.mkdir(exist_ok=True)
    lst, t, n = [], 0.0, 0
    for path, dur in items:
        # split an item at caption changes so captions switch on time
        cuts = sorted({c[0] for c in caps if t < c[0] < t + dur} | {t, t + dur})
        for a, b in zip(cuts, cuts[1:]):
            sp, tx = caption_at(caps, a + 1e-6)
            fr = Image.new("RGB", (1920, 1080)); fr.paste(content(path), (0, 0)); fr.paste(bar(sp, tx), (0, 960))
            p = folder / f"c{n:05d}.jpg"; fr.save(p, quality=92); n += 1
            lst.append((p, b - a))
        t += dur
    with open(folder / "list.txt", "w") as f:
        for p, d in lst: f.write(f"file '{p}'\nduration {d:.4f}\n")
        f.write(f"file '{lst[-1][0]}'\n")
    tmp = OUT / f"{name}.tmp.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(folder / "list.txt"),
                    "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-t", f"{t:.3f}", str(tmp)], check=True)
    tmp.rename(OUT / f"{name}.mp4")
    return t

def recording(name, extra):
    tl = json.loads((V / name / "timeline.json").read_text())
    frames, marks, end = tl["frames"], tl["marks"], tl["end"]
    items, shift, newmarks = [], 0.0, {}
    mark_iter = sorted(marks)
    for i, (ts, fn) in enumerate(frames):
        nxt = frames[i + 1][0] if i + 1 < len(frames) else end
        dur = max(nxt - ts, 0.001)
        # holds are added on the last frame before a mark
        for mt, mn in mark_iter:
            if ts < mt <= nxt and mn in extra:
                dur += extra[mn]
        items.append((V / name / fn, dur))
    t, mt_new = 0.0, {}
    for i, (ts, fn) in enumerate(frames):
        for mt, mn in mark_iter:
            if mn not in mt_new and mt <= ts + 1e-6:
                mt_new[mn] = t
        t += items[i][1]
    return items, mt_new, t

def caps_from(marks, table, speaker):
    return sorted((marks[m], speaker, txt) for m, txt in table.items() if m in marks)

segments = []
# 1. Presenter A, 0:00-1:20
segments.append(("s01", [(SL.format(1), 10)], [(0, "A", "VeriClaim is an explainable motor-claim prototype: every decision cites evidence a reviewer can reopen.")]))
segments.append(("s02", [(V / "t1.png", 16)], [(0, "A", "Normal case CLM-SYN-001, run from a clean clone: covered, automatic, €1,550, review score 0.")]))
segments.append(("s03", [(V / "t2.png", 24)], [
    (0, "A", "The cited archive line reads €1,850. The cited policy deductible is €300. €1,850 − €300 = €1,550."),
    (12, "A", "C-01 confirms collision coverage. C-05 applies the deductible. Review score 0: no contradiction.")]))
segments.append(("s04", [(SL.format(2), 30)], [
    (0, "A", "Intake records every fact with its source in a schema-validated EvidenceStore."),
    (15, "A", "The arbiter receives that validated EvidenceStore and the cited clause checks, never the raw files.")]))
# 2. Presenter B, 1:20-3:35 (135 s)
items, m, total = recording("rec002", {"upload": 3, "cleared": 4, "fields": 3.5, "prev_cur": 4.5, "photo": 3.5, "citations": 4, "end": 3})
segments.append(("s05", items, caps_from(m, {
    "open": "Case CLM-SYN-002, snapshot 1, in a fresh v8 review session.",
    "requests": "Two open requests: the repair estimate is missing, and the front photo shows no visible damage.",
    "upload": "We upload repair-estimate-002-degraded.pdf, a degraded synthetic scan.",
    "scan": "OCR has no proposal on this machine, so we verify the archived page and enter the fields by hand.",
    "open_pdf": "The cited PDF page, page 1: total 4,200 EUR, estimate dated 2026-11-21.",
    "fields": "We confirm page 1: date 2026-11-21, amount 4200, currency EUR.",
    "cleared": "The estimate request clears. The photo finding still blocks payment: human review, no payout.",
    "prev_cur": "Previous and current decisions, side by side.",
    "photo": "Next, the photo finding that still blocks payment.",
    "open_photo": "The archived photo: synthetic front view, no notable damage.",
    "note": "We record the simulated note: “Simulated inspection confirmed front bumper damage.”",
    "payout": "Reassessed: covered, automatic, €3,700 (€4,200 − €300). The previous decision stays alongside.",
    "citations": "The decision citations include the inspection note…",
    "open_note": "…and the citation opens the archived inspection note itself.",
}, "B")))
# 3. Presenter A, 3:35-4:35 (60 s)
items, m, total = recording("recp21", {"switch": 2.4, "end": 2.4})
segments.append(("s06", items, caps_from(m, {
    "fresh": "Fresh photo holdout: 24 synthetic cases, labels locked before the engines ran.",
    "fresh_row": "P21 should be covered automatically. Frozen v9 sent it to fraud review.",
    "fresh_case": "P21 is a separately drawn photo that only resembles P01. v9 flagged it as a reuse: score 0.60.",
    "open_images": "Both archived synthetic images: P21 and P01.",
    "switch": "Photo registration retest: v10 compares aligned image detail.",
    "v10": "v10 rejects the lookalike match. P21 returns to automatic coverage: €1,928, score 0.00.",
}, "A")))
# 4. Presenter B, 4:35-5:30 (55 s)
items, m, total = recording("recres", {"retest_table": 2, "end": 2})
segments.append(("s07", items, caps_from(m, {
    "fresh_table": "Comparison 1, fresh locked holdout: v8 13/24, v9 18/24.",
    "retest_table": "Comparison 2, retest on the SAME 24 cases after examining the failures: v10 24/24.",
}, "B")))
segments.append(("s08", [(SL.format(5), 55 - total)], [
    (0, "B", "v9 missed five reviews and made one unnecessary escalation. v10 corrected those six outcomes on the retest."),
    (16, "B", "Two separate comparisons: v10's performance on new cases remains unmeasured.")]))
# 5. Both, 5:30-6:00
segments.append(("s09", [(SL.format(6), 30)], [
    (0, "A + B", "The images and labels are synthetic, and the 002 inspection was simulated."),
    (10, "A + B", "Real-photo damage detection, accident causation and reviewer accuracy were outside the tested scope."),
    (20, "A + B", "Pick any citation in the decision: we will reopen its source with you.")]))

lens = []
for name, items, caps in segments:
    lens.append((name, render(name, items, caps)))
    print(name, round(lens[-1][1], 2), flush=True)
with open(OUT / "concat.txt", "w") as f:
    for name, _ in lens: f.write(f"file '{OUT / (name + '.mp4')}'\n")
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(OUT / "concat.txt"),
                "-c", "copy", "-movflags", "+faststart", str(OUT / "final.tmp.mp4")], check=True)
(OUT / "final.tmp.mp4").rename(OUT / "vericlaim-jury-demo.mp4")
print("total", round(sum(l for _, l in lens), 2))

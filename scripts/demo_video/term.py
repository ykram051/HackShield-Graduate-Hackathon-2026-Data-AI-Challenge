from PIL import Image, ImageDraw, ImageFont
M = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 25)
MB = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 25)
S = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 22)
def term(lines, hl, out, title):
    im = Image.new("RGB", (1920, 960), "#0b1220"); d = ImageDraw.Draw(im)
    d.rounded_rectangle([60, 40, 1860, 920], 18, fill="#111a2b", outline="#25324a", width=2)
    for i, c in enumerate(["#ef4444", "#f59e0b", "#22c55e"]): d.ellipse([90+i*34, 66, 110+i*34, 86], fill=c)
    d.text((960, 76), title, font=S, fill="#94a3b8", anchor="mm")
    y = 130
    for i, (kind, text) in enumerate(lines):
        if i in hl:
            d.rounded_rectangle([84, y-6, 1836, y+34], 6, fill="#3b2a07", outline="#f59e0b", width=2)
        col = {"cmd": "#7dd3fc", "out": "#e2e8f0", "dim": "#64748b"}[kind]
        d.text((100, y), ("$ " if kind == "cmd" else "") + text, font=MB if kind == "cmd" or i in hl else M, fill=col)
        y += 44
    im.save(out, quality=95)
demo = [l.rstrip("\n") for l in open("demo_out.txt")]
lines = [("cmd", "python -m vericlaim.demo")] + [("out", l) for l in demo]
term(lines, {1}, "t1.png", "Terminal - clean clone of BRANCH_SQUAD_two_much_data")
cite = [l.rstrip("\n") for l in open("cite_out.txt")]
snippet = "python - < open_001_citations.py   # README: Suivre une citation"
lines = [("cmd", snippet)] + [("out", l) for l in cite]
term(lines, {1, 2, 4, 6, 7, 8}, "t2.png", "Terminal - case CLM-SYN-001, snapshot 1 (data/raw/vericlaim-demo)")

"""Record the real local VeriClaim UI as timestamped JPEG frames, with step markers for captions."""
import asyncio, json, sys, time
from pathlib import Path
from playwright.async_api import async_playwright

BASE = "http://127.0.0.1:8765"
REPO = Path("/home/claude/repo")
W, H = 1920, 960            # UI area; the caption bar is added below it
FPS_GOAL = 12


class Recorder:
    def __init__(self, page, folder):
        self.page, self.folder = page, Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.frames, self.marks, self.running, self.t0 = [], [], False, None

    async def loop(self):
        n = 0
        while self.running:
            started = time.monotonic()
            path = self.folder / f"f{n:05d}.jpg"
            try:
                await self.page.screenshot(path=str(path), type="jpeg", quality=92)
                self.frames.append((time.monotonic() - self.t0, path.name))
                n += 1
            except Exception:
                pass
            await asyncio.sleep(max(0, 1 / FPS_GOAL - (time.monotonic() - started)))

    async def start(self):
        self.t0, self.running = time.monotonic(), True
        self.task = asyncio.create_task(self.loop())

    def mark(self, name):
        self.marks.append((time.monotonic() - self.t0, name))

    async def stop(self):
        await asyncio.sleep(0.3)
        self.running = False
        await self.task
        end = time.monotonic() - self.t0
        (self.folder / "timeline.json").write_text(json.dumps({"frames": self.frames, "marks": self.marks, "end": end}))


HIGHLIGHT_CSS = """
.vc-hl { outline: 4px solid #f59e0b !important; outline-offset: 4px; border-radius: 6px;
         box-shadow: 0 0 0 9999px rgba(15,23,42,0.06); transition: outline-color .2s; }
html { scroll-behavior: smooth; }
"""


async def highlight(page, locator, hold=0.0):
    await page.evaluate("document.querySelectorAll('.vc-hl').forEach(e=>e.classList.remove('vc-hl'))")
    if locator is not None:
        await locator.first.evaluate("e=>{e.classList.add('vc-hl'); e.scrollIntoView({behavior:'smooth', block:'center'});}")
    await asyncio.sleep(hold)


async def clear(page):
    await page.evaluate("document.querySelectorAll('.vc-hl').forEach(e=>e.classList.remove('vc-hl'))")


async def scroll_to(page, y, hold=0.0):
    await page.evaluate(f"window.scrollTo({{top:{y}, behavior:'smooth'}})")
    await asyncio.sleep(1.0 + hold)


async def goto(page, url):
    await page.goto(url)
    await page.add_style_tag(content=HIGHLIGHT_CSS)
    await asyncio.sleep(0.4)


async def type_slow(locator, text):
    await locator.click()
    await locator.fill("")
    await locator.press_sequentially(text, delay=110)


async def scene_002(browser, out):
    ctx = await browser.new_context(viewport={"width": 1422, "height": 711}, device_scale_factor=1.35)
    page = await ctx.new_page()
    await goto(page, f"{BASE}/?case=CLM-SYN-002")
    rec = Recorder(page, out)
    await rec.start()
    rec.mark("open")
    await highlight(page, page.locator("h2", has_text="CLM-SYN-002"), 3.5)
    rec.mark("requests")
    cur = page.locator("article", has_text="Current decision")
    await highlight(page, cur.locator("ul").first, 9)
    rec.mark("upload")
    await clear(page)
    await scroll_to(page, 0, 0.5)
    await highlight(page, page.locator("form[enctype]"), 1.5)
    await page.set_input_files("#file", str(REPO / "data/synthetic-dataset/uploads/repair-estimate-002-degraded.pdf"))
    await asyncio.sleep(2.5)
    await page.locator("form[enctype] button").click()
    await page.wait_for_load_state("load")
    await page.add_style_tag(content=HIGHLIGHT_CSS)
    await asyncio.sleep(1)
    rec.mark("scan")
    scan = page.locator("section", has_text="Confirm scan fields")
    await highlight(page, scan, 2)
    await highlight(page, scan.locator("iframe"), 4)
    rec.mark("open_pdf")
    await clear(page)
    await scan.locator("iframe").evaluate("""f=>{f.dataset.style=f.getAttribute('style')||'';
        f.setAttribute('style','position:fixed;left:2%;top:2%;width:96%;height:96%;z-index:99999;background:#fff;box-shadow:0 0 0 9999px rgba(15,23,42,.55);border-radius:8px')}""")
    await asyncio.sleep(9)
    await scan.locator("iframe").evaluate("f=>f.setAttribute('style', f.dataset.style)")
    await asyncio.sleep(0.5)
    rec.mark("fields")
    await highlight(page, scan.locator("form"), 1)
    await type_slow(scan.locator("input[name=estimate_date]"), "2026-11-21")
    await asyncio.sleep(0.6)
    await type_slow(scan.locator("input[name=estimate_amount]"), "4200")
    await asyncio.sleep(0.6)
    await type_slow(scan.locator("input[name=estimate_currency]"), "EUR")
    await asyncio.sleep(2.5)
    await scan.locator("button", has_text="Confirm fields").click()
    await page.wait_for_load_state("load")
    await page.add_style_tag(content=HIGHLIGHT_CSS)
    await asyncio.sleep(1)
    rec.mark("cleared")
    cur = page.locator("article", has_text="Current decision")
    await highlight(page, cur.locator("ul").first, 6)
    await highlight(page, cur.locator("p", has_text="Review score"), 5)
    rec.mark("prev_cur")
    await highlight(page, page.locator("div.columns").last, 8)
    rec.mark("photo")
    photo = page.locator("section.photo-review")
    await highlight(page, photo, 2)
    await highlight(page, photo.locator("img").first, 3)
    rec.mark("open_photo")
    link = photo.locator("div.columns > div a").first
    href = await link.get_attribute("href")
    await highlight(page, link, 1.5)
    await page.goto(BASE + href if href.startswith("/") else href)
    await asyncio.sleep(5)
    await page.go_back()
    await page.add_style_tag(content=HIGHLIGHT_CSS)
    await asyncio.sleep(0.5)
    photo = page.locator("section.photo-review")
    rec.mark("note")
    await highlight(page, photo.locator("form"), 1)
    await type_slow(photo.locator("textarea[name=note]"), "Simulated inspection confirmed front bumper damage.")
    await asyncio.sleep(2)
    await photo.locator("button").click()
    await page.wait_for_load_state("load")
    await page.add_style_tag(content=HIGHLIGHT_CSS)
    await asyncio.sleep(1)
    rec.mark("payout")
    cur = page.locator("article", has_text="Current decision")
    await highlight(page, cur.locator("p").first, 7)
    prev = page.locator("article", has_text="Previous decision")
    await highlight(page, prev.locator("p").first, 3)
    await highlight(page, cur.locator("p").first, 3)
    rec.mark("citations")
    det = cur.locator("details", has_text="Decision citations")
    await det.locator("summary").click()
    await asyncio.sleep(0.6)
    note = det.locator("a", has_text="inspection")
    if await note.count() == 0:
        note = det.locator("a", has_text="Simulated")
    await highlight(page, note, 4)
    rec.mark("open_note")
    href = await note.first.get_attribute("href")
    await clear(page)
    await page.goto(BASE + href if href.startswith("/") else href)
    await page.add_style_tag(content="pre{font-size:26px !important; padding:40px; white-space:pre-wrap}")
    await asyncio.sleep(6)
    rec.mark("end")
    await rec.stop()
    await ctx.close()


async def scene_p21(browser, out):
    ctx = await browser.new_context(viewport={"width": 1422, "height": 711}, device_scale_factor=1.35)
    page = await ctx.new_page()
    await goto(page, f"{BASE}/evaluation?comparison=photos-fresh&show=unnecessary-escalations&case=P21")
    rec = Recorder(page, out)
    await rec.start()
    rec.mark("fresh")
    await highlight(page, page.locator("table").first, 5)
    rec.mark("fresh_row")
    await highlight(page, page.locator("tr", has_text="P21").first, 5)
    rec.mark("fresh_case")
    case = page.locator("section#case")
    await highlight(page, case.locator("p", has_text="Locked reference"), 4)
    v9 = case.locator("article", has_text="image-evidence-v9")
    await highlight(page, v9.locator("p").first, 3)
    await highlight(page, v9.locator(".photo-pair"), 5)
    rec.mark("open_images")
    for i in range(2):
        href = await v9.locator(".photo-pair a").nth(i).get_attribute("href")
        await page.goto(BASE + href)
        await asyncio.sleep(3)
        await page.go_back()
        await page.add_style_tag(content=HIGHLIGHT_CSS)
        v9 = page.locator("section#case article", has_text="image-evidence-v9")
    await asyncio.sleep(0.5)
    rec.mark("switch")
    await goto(page, f"{BASE}/evaluation?comparison=photos-registered&case=P21")
    await highlight(page, page.locator("table").first, 4)
    await highlight(page, page.locator("tr", has_text="P21").first, 5)
    rec.mark("v10")
    case = page.locator("section#case")
    v10 = case.locator("article", has_text="image-evidence-v10")
    await highlight(page, v10.locator("p").first, 3)
    await highlight(page, v10, 8)
    rec.mark("end")
    await rec.stop()
    await ctx.close()


async def scene_results(browser, out):
    ctx = await browser.new_context(viewport={"width": 1422, "height": 711}, device_scale_factor=1.35)
    page = await ctx.new_page()
    await goto(page, f"{BASE}/evaluation?comparison=photos-fresh")
    rec = Recorder(page, out)
    await rec.start()
    rec.mark("fresh_table")
    await highlight(page, page.locator("section").first, 9)
    rec.mark("retest_table")
    await goto(page, f"{BASE}/evaluation?comparison=photos-registered")
    await highlight(page, page.locator("section").first, 6)
    await highlight(page, page.locator("table").nth(1), 6)
    rec.mark("end")
    await rec.stop()
    await ctx.close()


async def main(which):
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=False,
                                          args=["--no-sandbox", "--hide-scrollbars", "--force-device-scale-factor=1"])
        if which in ("002", "all"):
            await scene_002(browser, "/tmp/vid/rec002")
        if which in ("p21", "all"):
            await scene_p21(browser, "/tmp/vid/recp21")
        if which in ("results", "all"):
            await scene_results(browser, "/tmp/vid/recres")
        await browser.close()

asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "all"))

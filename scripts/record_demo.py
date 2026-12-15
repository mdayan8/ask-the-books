"""
Record the silent demo: four questions including a follow-up and the harder
comparative one, with the cursor moving and hovering so hover states show.
No narration and no captions - paced for a voice-over (about 85 seconds).
"""
import shutil, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "demo"
OUT.mkdir(parents=True, exist_ok=True)
PORT = 8018

srv = subprocess.Popen([sys.executable, str(ROOT / "src" / "server.py"), "--port", str(PORT)],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
for _ in range(60):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/meta", timeout=1); break
    except Exception:
        time.sleep(0.4)

path = None
try:
    with sync_playwright() as p:
        br = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                               args=["--no-sandbox", "--hide-scrollbars", "--font-render-hinting=none"])
        ctx = br.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1,
                             record_video_dir=str(OUT), record_video_size={"width": 1440, "height": 900})
        pg = ctx.new_page()

        def move(x, y, steps=26, wait=700):
            pg.mouse.move(x, y, steps=steps)
            pg.wait_for_timeout(wait)

        def hover(selector, wait=1600, dx=0.35, dy=0.45):
            node = pg.query_selector(selector)
            if not node:
                return
            b = node.bounding_box()
            if not b:
                return
            move(b["x"] + b["width"] * dx, b["y"] + b["height"] * dy, 30, wait)

        def type_q(q, delay=52):
            if not pg.is_visible("#q"):
                pg.click("[data-view=ask]")
                pg.wait_for_timeout(800)
            pg.wait_for_selector("#q", state="visible", timeout=10000)
            pg.click("#q")
            pg.type("#q", q, delay=delay)
            pg.wait_for_timeout(400)
            pg.press("#q", "Enter")
            pg.wait_for_selector(".answer", timeout=20000)
            pg.wait_for_timeout(2800)

        pg.goto(f"http://127.0.0.1:{PORT}/", wait_until="networkidle")
        pg.wait_for_timeout(2400)
        move(760, 470, 24, 1500)
        hover(".insight", 2400, 0.5, 0.4)
        move(760, 540, 20, 1000)

        pg.click("[data-view=ask]")
        pg.wait_for_timeout(1600)
        hover(".example", 1600, 0.4, 0.5)

        type_q("How much did Zomato pay us in October, and does it match our sales?")
        hover(".chart-wrap canvas", 2600, 0.30, 0.45)
        move(980, 470, 26, 1600)
        hover(".chart-wrap canvas", 2000, 0.62, 0.45)

        type_q("and for September?")
        hover(".chart-wrap canvas", 2200, 0.55, 0.5)

        type_q("Compare Zomato payouts to sales for each outlet in October")
        hover(".chart-wrap canvas", 2600, 0.25, 0.45)
        move(700, 430, 24, 1500)
        hover(".chart-wrap canvas", 2200, 0.70, 0.45)

        type_q("Which vendors are overdue, and what happens to cash if we pay them all this week?")
        hover(".chart-wrap canvas", 2800, 0.45, 0.45)
        pg.wait_for_timeout(1400)

        pg.click("[data-view=overview]")
        pg.wait_for_timeout(2000)
        hover("#c-mix", 1800, 0.35, 0.5)
        box = pg.query_selector("#c-mix").bounding_box()
        if box:
            pg.mouse.click(box["x"] + box["width"] * 0.30, box["y"] + box["height"] * 0.28)
        pg.wait_for_timeout(2400)
        hover(".kpi-row", 1800, 0.4, 0.5)
        pg.wait_for_timeout(1600)

        video = pg.video
        ctx.close()
        path = video.path()
        br.close()
finally:
    srv.terminate()

src = Path(path)
dest = OUT / "demo.webm"
if src != dest:
    shutil.move(str(src), str(dest))
print("recorded", dest, dest.stat().st_size // 1024, "KB")

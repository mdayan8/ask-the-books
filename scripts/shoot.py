"""Render the app in headless Chrome and capture screenshots for visual review."""
import subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PORT = 8011
SHOTS = ROOT / "build" / "shots"
SHOTS.mkdir(parents=True, exist_ok=True)

srv = subprocess.Popen([sys.executable, str(ROOT / "src" / "server.py"), "--port", str(PORT)],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
for _ in range(60):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/meta", timeout=1); break
    except Exception:
        time.sleep(0.4)

try:
    with sync_playwright() as p:
        br = p.chromium.launch(executable_path="/usr/bin/google-chrome",
                               args=["--no-sandbox", "--font-render-hinting=none"])
        pg = br.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"http://127.0.0.1:{PORT}/", wait_until="networkidle")
        pg.wait_for_timeout(1500)
        pg.screenshot(path=str(SHOTS / "01-overview.png"))

        pg.click("[data-view=ask]")
        pg.wait_for_timeout(600)
        pg.screenshot(path=str(SHOTS / "02-ask-hello.png"))

        def ask(q, name, wait=2200):
            pg.fill("#q", q)
            pg.press("#q", "Enter")
            pg.wait_for_selector(".answer", timeout=20000)
            pg.wait_for_timeout(wait)
            pg.screenshot(path=str(SHOTS / name))

        ask("How much did Zomato pay us in October, and does it match our sales?", "03-reconcile.png", 2600)
        btns = pg.query_selector_all(".src-btn")
        if btns:
            btns[-1].click()
            pg.wait_for_timeout(800)
            pg.screenshot(path=str(SHOTS / "04-drawer.png"))
            pg.click("#drawer-close")
            pg.wait_for_timeout(400)
        ask("Which vendors haven't we paid, and how much do we owe them?", "05-payables.png")
        ask("How much commission did Swiggy charge us?", "05b-share.png", 2400)
        ask("What was our net sales in November?", "05c-kpi.png", 1800)
        ask("Which vendors are overdue, and what happens to cash if we pay them all this week?", "06-overdue.png")

        pg.click("[data-view=overview]")
        pg.wait_for_timeout(1600)
        # exercise a filter through the UI
        pg.select_option("#f-outlet", "BLR01")
        pg.wait_for_timeout(1600)
        pg.screenshot(path=str(SHOTS / "07-overview-filtered.png"), full_page=True)
        pg.click("#f-clear")
        pg.wait_for_timeout(1200)

        pg.click("[data-view=quality]")
        pg.wait_for_timeout(900)
        pg.screenshot(path=str(SHOTS / "08-quality.png"), full_page=True)
        pg.click("[data-view=method]")
        pg.wait_for_timeout(800)
        pg.screenshot(path=str(SHOTS / "09-method.png"), full_page=True)
        print("page errors:", errs[:3])
        br.close()
finally:
    srv.terminate()
print("shots:", sorted(x.name for x in SHOTS.glob("*.png")))

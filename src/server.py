"""
HTTP server: static UI + JSON API. Standard library only, no build step.

    python3 src/server.py --port 8000
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import threading
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import engine
import quality

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"

SESSIONS: dict[str, dict] = {}
LOCK = threading.Lock()
OVERVIEW_CACHE: dict = {}
QUALITY_CACHE: dict = {}


class Handler(BaseHTTPRequestHandler):
    server_version = "NammaOota/1.0"

    def log_message(self, fmt, *args):  # quiet by default
        if self.server.verbose:
            super().log_message(fmt, *args)

    # ------------------------------------------------------------------ utils
    def _send(self, code: int, body: bytes, ctype: str = "application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, default=str).encode(), "application/json")

    def _static(self, path: Path):
        if not path.exists() or not path.is_file():
            self._send(404, b'{"error":"not found"}')
            return
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if path.suffix == ".woff2":
            ctype = "font/woff2"
        self._send(200, path.read_bytes(), ctype)

    # ------------------------------------------------------------------ routes
    def do_GET(self):
        p, _, qs = self.path.partition("?")
        q = urllib.parse.parse_qs(qs)
        if p == "/":
            return self._static(WEB / "index.html")
        if p == "/api/meta":
            return self._json(meta())
        if p == "/api/overview":
            filters = {k: v[0] for k, v in q.items() if k in ("month", "outlet", "channel") and v[0]}
            return self._json(quality.overview(filters))
        if p == "/api/quality":
            return self._json(cached(QUALITY_CACHE, quality.findings))
        return self._static(WEB / p.lstrip("/"))

    def do_POST(self):
        p = self.path.split("?")[0]
        if p != "/api/ask":
            return self._json({"error": "not found"}, 404)
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._json({"error": "bad json"}, 400)
        question = (body.get("question") or "").strip()
        if not question:
            return self._json({"error": "empty question"}, 400)
        sid = body.get("session") or "default"
        ctx = {k: v for k, v in (body.get("filters") or {}).items() if v}
        with LOCK:
            session = SESSIONS.setdefault(sid, {})
        try:
            payload = engine.ask(question, session, ctx)
        except Exception as exc:  # never leak a stack trace to the UI
            payload = {
                "intent": "error",
                "question": question,
                "headline": {"label": "Could not answer that", "value": "—",
                             "sub": "the question did not map to a query I can run safely"},
                "narrative": [f"I could not turn that into a query ({type(exc).__name__}). "
                              "Try naming a measure, a month or an outlet."],
                "checks": [], "provenance": {"sheets": [], "filters": {}, "sql": "", "steps": []},
                "suggestions": [], "followups": [],
            }
        return self._json(payload)


def cached(store: dict, fn):
    if "value" not in store:
        store["value"] = fn()
    return store["value"]


SRC_TABS = [("Readme", 19), ("Summary", 44), ("Outlets", 9), ("Daily sales", 2946),
            ("Catering invoices", 34), ("Aggregator payouts", 208), ("Vendors", 100),
            ("Purchase invoices", 150), ("Vendor payables", 53), ("Petty cash", 218),
            ("Cash-UPI variance", 159), ("Bank accounts", 4), ("Bank statement", 2087)]


def meta() -> dict:
    return {
        "company": "Namma Oota Kitchens Pvt Ltd",
        "period": "1 Sep 2026 to 30 Nov 2026",
        "outlets": 8,
        "tabs": [{"name": t, "rows": int(n)} for t, n in SRC_TABS],
        "outlets_list": [{"code": r[0], "name": r[1]} for r in
                         engine._con.execute("SELECT outlet_code, outlet FROM outlets WHERE outlet_code LIKE 'BLR%' "
                                             "ORDER BY outlet_code").fetchall()],
        "row_total": sum(int(n) for _, n in SRC_TABS),
        "suggestions": [
            "How much did Zomato pay us in October, and does it match our sales?",
            "Which vendors haven't we paid, and how much do we owe them?",
            "Which outlet did best last month?",
            "Compare Zomato payouts to sales for each outlet in October",
            "Which vendors are overdue, and what happens to cash if we pay them all this week?",
            "Does the money reach the bank?",
            "How much commission did Swiggy charge us?",
            "Why did sales fall?",
        ],
        "session": uuid.uuid4().hex,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    engine.boot()
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    httpd.verbose = args.verbose
    print(f"listening on http://{args.host}:{args.port}")
    httpd.serve_forever()


if __name__ == "__main__":
    main()

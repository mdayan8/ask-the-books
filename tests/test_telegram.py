"""
End-to-end test of the Telegram adapter against a stub Bot API.

Proves the channel path works without a real bot token: updates in, engine run,
photo and text out.
"""
import json
import sys
import urllib.parse
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import engine            # noqa: E402
import telegram_bot      # noqa: E402

SENT = []
UPDATES = [
    {"update_id": 1, "message": {"message_id": 10, "chat": {"id": 42}, "date": 0,
                                 "text": "Which vendors haven't we paid, and how much do we owe them?"}},
    {"update_id": 2, "message": {"message_id": 11, "chat": {"id": 42}, "date": 0, "text": "/help"}},
]


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/botTEST/getUpdates"):
            payload = UPDATES.pop(0) if UPDATES else None
            return self._json({"ok": True, "result": [payload] if payload else []})
        self._json({"ok": True, "result": {}})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n)
        method = self.path.split("/")[-1]
        if method == "getUpdates":
            payload = UPDATES.pop(0) if UPDATES else None
            return self._json({"ok": True, "result": [payload] if payload else []})
        if method in ("sendMessage", "sendPhoto"):
            SENT.append({"method": method, "size": len(raw),
                         "body": urllib.parse.unquote_plus(raw.decode("utf-8", "replace"))})
        self._json({"ok": True, "result": {"message_id": len(SENT)}})


def main():
    engine.boot()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        telegram_bot.run("TEST", f"http://127.0.0.1:{port}", once=True)
        # second cycle picks up /help
        telegram_bot.run("TEST", f"http://127.0.0.1:{port}", once=True)
    finally:
        srv.shutdown()
    methods = [s["method"] for s in SENT]
    print("calls:", methods)
    assert "sendPhoto" in methods, "no chart was sent"
    assert "sendMessage" in methods, "no text was sent"
    text_calls = [s["body"] for s in SENT if s["method"] == "sendMessage"]
    joined = " ".join(text_calls)
    assert "Owed to vendors" in joined, joined[:300]
    assert "Namma Oota books" in joined, "help reply missing"
    print("telegram adapter: photo + text delivered end to end")


if __name__ == "__main__":
    main()

"""
Telegram channel adapter.

Long-polls the Bot API, runs the same engine as the web UI, and replies with the
headline, the narrative, the checks and a rendered chart. No webhook and no open
port, so it runs anywhere a Python process can run.

    python3 src/telegram_bot.py --token <bot token>
    python3 src/telegram_bot.py --token test --base-url http://127.0.0.1:8099 --once

--base-url exists so the adapter can be tested against a stub Bot API.
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

import engine

ROOT = Path(__file__).resolve().parent.parent
MEDIA = ROOT / "build" / "telegram"
SESSIONS: dict[str, dict] = {}

HELP = (
    "Ask me about the Namma Oota books (Sep-Nov 2026). Examples:\n"
    "• How much did Zomato pay us in October, and does it match our sales?\n"
    "• Which vendors haven't we paid?\n"
    "• Which outlet did best last month?\n"
    "• Does the money reach the bank?\n"
    "Every answer carries the tab and the checks behind it."
)


class Telegram:
    def __init__(self, token: str, base_url: str = "https://api.telegram.org"):
        self.token = token
        self.base = base_url.rstrip("/")

    def _call(self, method: str, params: dict | None = None, files: dict | None = None):
        url = f"{self.base}/bot{self.token}/{method}"
        if files:
            body, ctype = _multipart(params or {}, files)
            req = urllib.request.Request(url, data=body, headers={"Content-Type": ctype})
        else:
            data = urllib.parse.urlencode(params or {}).encode()
            req = urllib.request.Request(url, data=data)
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = json.loads(resp.read().decode())
        if not payload.get("ok"):
            raise RuntimeError(f"telegram {method} failed: {payload}")
        return payload["result"]

    def get_updates(self, offset: int | None = None, timeout: int = 25):
        params = {"timeout": timeout, "allowed_updates": json.dumps(["message"])}
        if offset:
            params["offset"] = offset
        return self._call("getUpdates", params)

    def send_message(self, chat_id, text: str):
        return self._call("sendMessage", {"chat_id": chat_id, "text": text,
                                          "disable_web_page_preview": "true"})

    def send_photo(self, chat_id, path: Path, caption: str = ""):
        return self._call("sendPhoto", {"chat_id": chat_id, "caption": caption[:1000]},
                          files={"photo": Path(path)})

    def download(self, file_id: str, dest: Path) -> Path:
        info = self._call("getFile", {"file_id": file_id})
        url = f"{self.base}/file/bot{self.token}/{info['file_path']}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=60) as r, open(dest, "wb") as f:
            f.write(r.read())
        return dest


def _multipart(params: dict, files: dict):
    boundary = "----nammaoota7f3a"
    out = bytearray()
    for k, v in params.items():
        out += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    for k, path in files.items():
        path = Path(path)
        out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"; "
                f"filename=\"{path.name}\"\r\nContent-Type: image/png\r\n\r\n").encode()
        out += path.read_bytes() + b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"


# ------------------------------------------------------------------ rendering
def format_answer(p: dict) -> str:
    head = p["headline"]
    lines = [f"{head['label']}: {head['value']}"]
    if head.get("sub"):
        lines.append(head["sub"])
    lines.append("")
    for para in (p.get("narrative") or [])[:3]:
        lines.append(para)
    checks = [c for c in (p.get("checks") or []) if c.get("pass") is not None]
    if checks:
        lines.append("")
        ok = all(c["pass"] for c in checks)
        lines.append(("✓ " if ok else "! ") + "; ".join(c["label"] for c in checks))
    lines.append("")
    lines.append("Reply with a follow-up like \"and for October?\" or \"break that down by outlet\".")
    return "\n".join(lines)


def chart_png(p: dict, path: Path) -> Path | None:
    """Render the answer's chart with matplotlib so the channel can send a picture."""
    spec = None
    if p.get("bridge"):
        spec = {"type": "waterfall", "labels": p["bridge"]["labels"], "values": p["bridge"]["values"]}
    elif p.get("chart"):
        c = p["chart"]
        spec = {"type": c.get("type"), "labels": c.get("labels") or [],
                "datasets": [{"label": d.get("label", ""), "data": d["data"]} for d in c["datasets"]]}
    if not spec:
        return None
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 4.2), dpi=150)
    fig.patch.set_facecolor("#0f141b")
    ax.set_facecolor("#0f141b")
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#2a3746")
    ax.tick_params(colors="#8d9cad", labelsize=8)
    ax.yaxis.grid(True, color="#1f2a38", linewidth=.8)
    ax.set_axisbelow(True)
    lakh = FuncFormatter(lambda v, _: f"₹{v/1e5:.0f}L" if abs(v) >= 1e5 else f"₹{v:,.0f}")

    if spec["type"] == "waterfall":
        labels, vals = spec["labels"], spec["values"]
        run = 0
        for i, (lab, v) in enumerate(zip(labels, vals)):
            last = i == len(vals) - 1
            if i == 0:
                ax.bar(lab, v, color="#f2b45c", width=.6); run = v
            elif last:
                ax.bar(lab, v, color="#3ddc97", width=.6)
            else:
                ax.bar(lab, v, bottom=run, color="#ff6f6f" if v < 0 else "#3ddc97", width=.6)
                run += v
        ax.set_xticklabels(labels, rotation=18, ha="right", fontsize=7.5)
    elif spec["type"] == "hbar":
        labels = spec["labels"][:10]
        vals = spec["datasets"][0]["data"][:10]
        ax.barh(labels[::-1], vals[::-1], color="#f2b45c", height=.6)
        ax.xaxis.grid(True, color="#1f2a38", linewidth=.8)
        ax.yaxis.grid(False)
        ax.xaxis.set_major_formatter(lakh)
        ax.set_yticks(range(len(labels)))
        ax.set_yticklabels([l[:24] for l in labels[::-1]], fontsize=7.5)
    elif spec["type"] == "line":
        ax.plot(spec["labels"], spec["datasets"][0]["data"], color="#6aa9ff", linewidth=1.6)
        ax.yaxis.set_major_formatter(lakh)
        step = max(1, len(spec["labels"]) // 8)
        ax.set_xticks(range(0, len(spec["labels"]), step))
        ax.set_xticklabels(spec["labels"][::step], rotation=0, fontsize=7)
    else:
        labels = spec["labels"][:9]
        n = len(spec["datasets"])
        width = .8 / max(n, 1)
        colors = ["#f2b45c", "#6aa9ff", "#3ddc97", "#a78bfa", "#f472b6"]
        for i, ds in enumerate(spec["datasets"]):
            xs = [x + i * width for x in range(len(labels))]
            ax.bar(xs, ds["data"][:len(labels)], width=width, label=ds["label"], color=colors[i % 5])
        ax.set_xticks([x + width * (n - 1) / 2 for x in range(len(labels))])
        ax.set_xticklabels([l[:18] for l in labels], rotation=20, ha="right", fontsize=7.5)
        if n > 1:
            leg = ax.legend(fontsize=7, frameon=False, loc="upper right")
            for t in leg.get_texts():
                t.set_color("#8d9cad")
        ax.yaxis.set_major_formatter(lakh)

    fig.tight_layout()
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path


# ------------------------------------------------------------------ loop
def handle(tg: Telegram, msg: dict, media_dir: Path = MEDIA) -> list[str]:
    chat_id = msg["chat"]["id"]
    text = (msg.get("text") or "").strip()
    if not text and msg.get("voice"):
        text = ""
        reply = ("I got a voice note. Transcription is wired but needs a speech-to-text key "
                 "configured on the server; meanwhile type the question and I will answer it.")
        tg.send_message(chat_id, reply)
        return [reply]
    if not text:
        return []
    if text.lower() in ("/start", "/help", "help"):
        tg.send_message(chat_id, HELP)
        return [HELP]
    session = SESSIONS.setdefault(str(chat_id), {})
    payload = engine.ask(text, session)
    body = format_answer(payload)
    png = chart_png(payload, media_dir / f"chart-{abs(hash(text)) % 10**8}.png")
    if png:
        tg.send_photo(chat_id, png, f"{payload['headline']['label']} — {payload['headline']['value']}")
    tg.send_message(chat_id, body)
    return [body]


def run(token: str, base_url: str, once: bool = False, poll_timeout: int = 25):
    tg = Telegram(token, base_url)
    offset = None
    print("telegram adapter up")
    while True:
        updates = tg.get_updates(offset, poll_timeout)
        for upd in updates:
            offset = upd["update_id"] + 1
            msg = upd.get("message")
            if msg:
                handle(tg, msg)
        if once:
            return


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--token", required=True)
    ap.add_argument("--base-url", default="https://api.telegram.org")
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    engine.boot()
    run(args.token, args.base_url, args.once)


if __name__ == "__main__":
    main()

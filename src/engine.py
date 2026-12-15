"""Engine: question in, grounded answer payload out."""
from __future__ import annotations

from pathlib import Path

import answers
import nlp
import semantic as S
import verify  # noqa: F401  (warms the independent recomputation path)

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "build" / "warehouse.duckdb"

_con = None


def boot():
    global _con
    _con = S.connect(DB)
    names = [r[0] for r in _con.execute("SELECT DISTINCT vendor_name_raw FROM purchases").fetchall()]
    return names


VENDOR_NAMES = []


def ask(question: str, session: dict | None = None, filters: dict | None = None) -> dict:
    if _con is None:
        VENDOR_NAMES.extend(boot())
    session = session if session is not None else {}
    ent = nlp.parse(question, VENDOR_NAMES)
    payload = answers.dispatch(question, ent, session, ctx=filters or {})
    payload["question"] = question
    payload["entities"] = {k: ent[k] for k in ("months", "outlet", "aggregator", "channel", "vendor", "intent")}
    return payload

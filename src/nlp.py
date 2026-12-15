"""
Deterministic question parser.

Maps a plain-English question onto entities (month, outlet, aggregator, vendor,
category) and an intent key. No model is involved, so the same question always
lands on the same query. Anything it cannot place returns intent='help' rather
than guessing a number.
"""
from __future__ import annotations

import re
import difflib

MONTHS = {
    "sep": "Sep-2026", "sept": "Sep-2026", "september": "Sep-2026",
    "oct": "Oct-2026", "october": "Oct-2026",
    "nov": "Nov-2026", "november": "Nov-2026",
}
DATA_MONTHS = ["Sep-2026", "Oct-2026", "Nov-2026"]
LAST_MONTH = "Nov-2026"          # the data ends 30 Nov 2026

CHANNELS = {"dine-in": "Dine-in", "dinein": "Dine-in", "dine in": "Dine-in",
            "takeaway": "Takeaway", "take away": "Takeaway", "take-away": "Takeaway",
            "delivery": "Swiggy"}

OUTLET_WORDS = {
    "koramangala": "BLR01", "kormangala": "BLR01", "blr01": "BLR01",
    "indiranagar": "BLR02", "indira nagar": "BLR02", "blr02": "BLR02",
    "hsr": "BLR03", "hsr layout": "BLR03", "blr03": "BLR03",
    "whitefield": "BLR04", "blr04": "BLR04",
    "jayanagar": "BLR05", "blr05": "BLR05",
    "jp nagar": "BLR06", "jpnagar": "BLR06", "blr06": "BLR06",
    "malleshwaram": "BLR07", "malleswaram": "BLR07", "blr07": "BLR07",
    "electronic city": "BLR08", "ecity": "BLR08", "blr08": "BLR08",
}

CATEGORY_WORDS = {
    "vegetable": "Vegetables & Fruits", "vegetables": "Vegetables & Fruits", "veg": "Vegetables & Fruits",
    "dairy": "Dairy", "milk": "Dairy",
    "meat": "Meat & Poultry", "poultry": "Meat & Poultry", "chicken": "Meat & Poultry",
    "grocery": "Groceries & Staples", "groceries": "Groceries & Staples", "staples": "Groceries & Staples",
    "packaging": "Packaging",
    "lpg": "LPG / Fuel", "fuel": "LPG / Fuel", "gas": "LPG / Fuel",
    "cleaning": "Cleaning & Housekeeping", "housekeeping": "Cleaning & Housekeeping",
    "beverage": "Beverages", "beverages": "Beverages", "tea": "Beverages", "coffee": "Beverages",
    "equipment": "Equipment & Maintenance", "maintenance": "Equipment & Maintenance",
    "seafood": "Seafood", "bakery": "Bakery", "rent": None,
}

MEASURE_WORDS = [
    ("net_sales", ["net sales", "sales", "revenue", "turnover", "topline", "billed"]),
    ("gross_sales", ["gross sales", "gross"]),
    ("orders", ["orders", "order count", "footfall"]),
    ("discounts", ["discount", "discounts"]),
    ("loyalty", ["loyalty"]),
    ("payout_expected", ["payout", "payouts", "settlement", "settlements", "paid us", "pay us"]),
    ("agg_commission", ["commission"]),
    ("agg_penalties", ["penalt", "penalties"]),
    ("agg_ads", ["ads", "advertising", "promotions"]),
    ("agg_tds", ["tds"]),
    ("outstanding", ["owe", "owed", "outstanding", "payable", "payables", "unpaid", "haven't paid",
                     "not paid", "due to vendors", "balance"]),
    ("overdue", ["overdue", "past due", "late"]),
    ("catering_outstanding", ["catering receivable", "catering outstanding"]),
    ("petty_cash", ["petty", "petty cash"]),
    ("cash_variance", ["variance", "shortage", "cash short", "short by", "difference in cash"]),
    ("gst_collected", ["gst collected", "gst on sales", "output gst"]),
    ("gst_on_purchases", ["input gst", "gst on purchases"]),
]


def norm(text: str) -> str:
    t = text.lower().strip()
    t = t.replace("₹", " rs ").replace("rupees", " rs ")
    t = re.sub(r"[’']s\b", "s", t)
    t = re.sub(r"[^a-z0-9%\-/ ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def find_month(t: str):
    found = []
    for w, m in MONTHS.items():
        if re.search(rf"\b{w}\b", t):
            if m not in found:
                found.append(m)
    if not found:
        if re.search(r"\blast month\b|\bprevious month\b|\bthis month\b|\bnow\b|\bcurrent month\b", t):
            found = [LAST_MONTH]
        elif re.search(r"\bq3\b|\bquarter\b|\bthree months\b|\b3 months\b|\bperiod\b|\bso far\b|\bsep to nov\b|\boverall\b|\btotal\b|\ball months\b", t):
            found = []
        else:
            found = []
    return found


def find_outlet(t: str):
    # longest phrase first so "hsr layout" beats "hsr"
    for phrase in sorted(OUTLET_WORDS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(phrase)}\b", t):
            return OUTLET_WORDS[phrase]
    return None


def find_aggregator(t: str):
    has_sw = "swiggy" in t
    has_zo = "zomato" in t
    if has_sw and not has_zo:
        return "Swiggy"
    if has_zo and not has_sw:
        return "Zomato"
    return None


def find_channel(t: str):
    for phrase in sorted(CHANNELS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(phrase)}\b", t):
            return CHANNELS[phrase]
    return None


def find_category(t: str):
    for w in sorted(CATEGORY_WORDS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(w)}\b", t) and CATEGORY_WORDS[w]:
            return CATEGORY_WORDS[w]
    return None


def find_vendor(t: str, vendor_names: list[str]):
    """Fuzzy match a vendor name or its distinctive words."""
    if not vendor_names:
        return None
    low = {v.lower(): v for v in vendor_names}
    for v_low, v in low.items():
        if v_low in t:
            return v
    best, score = None, 0.0
    words = [w for w in re.findall(r"[a-z]{4,}", t)]
    for v_low, v in low.items():
        core = [w for w in re.findall(r"[a-z]{4,}", v_low) if w not in
                ("pvt", "ltd", "llp", "private", "limited", "agencies", "services", "supplies",
                 "enterprises", "traders", "trading", "company", "co")]
        if not core:
            continue
        hits = sum(1 for w in core if any(difflib.SequenceMatcher(None, w, q).ratio() > 0.85 for q in words))
        if hits and hits / len(core) >= 0.5:
            s = hits / len(core)
            if s > score:
                best, score = v, s
    return best


def find_measure(t: str):
    for key, words in MEASURE_WORDS:
        for w in words:
            if re.search(rf"\b{re.escape(w)}\b", t):
                return key, w
    return None, None


def parse(text: str, vendor_names: list[str], prev: dict | None = None) -> dict:
    t = norm(text)
    ent = {
        "raw": text,
        "norm": t,
        "months": find_month(t),
        "outlet": find_outlet(t),
        "aggregator": find_aggregator(t),
        "channel": find_channel(t),
        "category": find_category(t),
        "vendor": find_vendor(t, vendor_names),
        "measure_word": find_measure(t)[0],
        "limit": 10,
    }
    m = re.search(r"\b(?:top|first|best|worst|bottom)\s+(\d{1,2})\b", t)
    if m:
        ent["limit"] = min(50, int(m.group(1)))
    ent["intent"] = classify(t, ent)
    return ent


# ---------------------------------------------------------------- intents
CONTENT_WORDS = {"sales", "sale", "revenue", "payout", "payouts", "settlement", "vendor", "vendors",
                 "supplier", "suppliers", "outstanding", "owe", "owed", "gst", "cash", "bank",
                 "catering", "purchase", "purchases", "spend", "spent", "commission", "penalties",
                 "orders", "money", "petty", "variance", "trend", "daily", "overdue", "invoice",
                 "invoices", "payables", "receivable", "deduction", "deductions", "ads", "tds"}


def looks_like_followup(t: str):
    """Distinguish 'and for October?' from a fresh question that merely starts with a
    similar word ('why did sales fall?')."""
    words = set(re.findall(r"[a-z]+", t))
    if re.match(r"^show (me )?(the )?(rows|data|underlying|source)", t):
        return "rows"
    if re.match(r"^why( is that| so| not|\?)?$", t):
        return "why"
    if t.startswith("break") or t.startswith("by ") or t.startswith("now break") or t.startswith("split"):
        return "dim"
    for pre in ("and ", "what about", "same for", "how about", "now ", "for ", "also ", "what if", "then "):
        if t.startswith(pre) and not (words & CONTENT_WORDS):
            return "params"
    return None


def classify(t: str, e: dict) -> str:
    has = lambda *ws: any(re.search(rf"\b{re.escape(w)}\b", t) for w in ws)

    if has("match", "matches", "reconcile", "reconcil", "tie", "ties", "agree") and \
            (has("sale", "sales", "payout", "settlement") or e["aggregator"]):
        return "reconcile"
    if has("gap") and has("outlet", "outlets", "each", "every", "per"):
        return "gap_by_outlet"
    if has("compare") and has("sale", "sales") and has("payout", "payouts", "settlement"):
        return "gap_by_outlet"
    if has("overdue", "late") and has("cash", "pay", "paying", "week", "afford"):
        return "overdue_cash"
    if e["measure_word"] == "payout_expected" or has("payout", "payouts", "settlement", "settlements"):
        if has("commission", "deduction", "deductions", "charges", "fees", "penalt", "ads", "tds"):
            return "deductions"
        return "payout"
    if has("commission", "deduction", "deductions", "penalt", "ads", "tds"):
        return "deductions"
    # catering before payables so "which catering invoices are overdue" lands here
    if has("catering", "client", "clients"):
        return "catering"
    # bank before payables so "bank balance" is not read as a payable
    if has("bank", "cashflow", "cash flow", "cash position") or (has("balance") and has("bank", "account")):
        if has("reach", "trail", "deposit", "settle", "reconcil"):
            return "money_trail"
        return "bank"
    if has("best", "worst", "top", "highest", "lowest", "strongest", "weakest", "rank", "ranking",
           "biggest", "largest", "most") and has("vendor", "vendors", "supplier", "suppliers", "spend", "spent"):
        return "top_vendors"
    if e["measure_word"] in ("outstanding", "overdue") or has("owe", "owed", "outstanding", "payable",
                                                             "payables", "unpaid", "vendor", "vendors"):
        if has("overdue", "late", "past due"):
            return "overdue_vendors"
        return "payables"
    if has("petty"):
        return "petty_cash"
    if has("cash", "variance", "shortage") or has("short"):
        if has("deposit", "banked", "bank"):
            return "money_trail"
        return "cash_variance"
    if has("best", "worst", "top", "highest", "lowest", "strongest", "weakest", "rank", "ranking") and \
            (has("outlet", "outlets", "store", "stores", "branch", "branches") or not e["outlet"]):
        if has("cashier", "cashiers"):
            return "cash_variance"
        return "best_outlet"
    if has("why", "explain", "what happened", "reason", "drop", "decline", "fall", "fell", "changed"):
        return "why"
    if has("purchase", "purchases", "spend", "spent", "spending", "supplier", "suppliers", "invoice", "invoices"):
        return "purchases"
    if has("gst", "tax"):
        return "gst"
    if has("trend", "daily", "day by day", "each day", "by day", "line", "graph"):
        return "trend"
    if has("order", "orders", "average", "aov", "ticket"):
        return "orders"
    if e["measure_word"] or has("sale", "sales", "revenue"):
        return "sales"
    if has("help", "what can you", "what do you", "example", "questions"):
        return "help"
    return "help"

"""
Independent recomputation.

This module deliberately does not import etl.py or semantic.py. It reads the
workbook with pandas and recomputes a measure with its own parsing, so an answer
can be checked against a second implementation rather than against itself.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "karbon.xlsx"

_CACHE: dict = {}

ALIAS = {
    "blr01": "BLR01", "koramangala": "BLR01", "kormangala": "BLR01",
    "blr02": "BLR02", "indiranagar": "BLR02", "indira nagar": "BLR02",
    "blr03": "BLR03", "hsr layout": "BLR03",
    "blr04": "BLR04", "whitefield": "BLR04",
    "blr05": "BLR05", "jayanagar": "BLR05",
    "blr06": "BLR06", "jp nagar": "BLR06",
    "blr07": "BLR07", "malleshwaram": "BLR07", "malleswaram": "BLR07",
    "blr08": "BLR08", "electronic city": "BLR08",
}


def _book():
    if "wb" not in _CACHE:
        _CACHE["wb"] = pd.read_excel(DATA, sheet_name=None)
    return _CACHE["wb"]


import re as _re

_FMTS = [
    (r"^(\d{4})-(\d{2})-(\d{2})", lambda m: (int(m.group(1)), int(m.group(2)), int(m.group(3)))),
    (r"^(\d{1,2})-(\d{1,2})-(\d{4})$", lambda m: (int(m.group(3)), int(m.group(2)), int(m.group(1)))),
    (r"^(\d{1,2})/(\d{1,2})/(\d{2})$", lambda m: (2000 + int(m.group(3)), int(m.group(2)), int(m.group(1)))),
    (r"^(\d{1,2})[ -]([A-Za-z]{3})[a-z]*[ -](\d{4})$",
     lambda m: (int(m.group(3)), {"jan":1,"feb":2,"mar":3,"apr":4,"may":5,"jun":6,"jul":7,"aug":8,
                                   "sep":9,"oct":10,"nov":11,"dec":12}[m.group(2).lower()], int(m.group(1)))),
]


def _pmonth(raw):
    """Independent date parse: returns 'Sep-2026' style or None."""
    txt = str(raw).strip()
    for rx, take in _FMTS:
        m = _re.match(rx, txt)
        if m:
            y, mo, _d = take(m)
            return ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov",
                    "Dec"][mo - 1] + f"-{y}"
    return None


def _month(dates):
    return pd.to_datetime(dates).dt.strftime("%b-%Y")


def recompute(measure: str, filters: dict) -> float:
    """Recompute one measure straight from the workbook."""
    wb = _book()
    month = filters.get("month")
    outlet = filters.get("outlet")
    agg = filters.get("aggregator")

    if measure in ("net_sales", "gross_sales", "orders", "discounts", "loyalty",
                   "cash_sales", "upi_sales", "card_sales", "gst_collected"):
        col = {"net_sales": "Net sales", "gross_sales": "Gross sales", "orders": "Orders",
               "discounts": "Discounts", "loyalty": "Loyalty redeemed", "cash_sales": "Cash",
               "upi_sales": "UPI", "card_sales": "Card", "gst_collected": "GST @5%"}[measure]
        df = wb["Daily sales"]
        if month:
            df = df[_month(df["Date"]) == month]
        if outlet:
            df = df[df["Outlet code"] == outlet]
        if agg:
            df = df[df["Channel"] == agg]
        if filters.get("channel"):
            df = df[df["Channel"] == filters["channel"]]
        return round(float(df[col].sum()), 2)

    if measure in ("payout_expected", "payout_received", "net_order_value", "agg_commission",
                   "agg_penalties", "agg_ads", "agg_tds", "agg_gst_on_commission"):
        col = {"payout_expected": "Payout expected", "payout_received": "Amount received",
               "net_order_value": "Net order value", "agg_commission": "Commission",
               "agg_penalties": "Penalties", "agg_ads": "Ads / promotions",
               "agg_tds": "TDS 194-O", "agg_gst_on_commission": "GST on commission (18%)"}[measure]
        df = wb["Aggregator payouts"]
        if month:
            df = df[_month(df["Period to"]) == month]
        if agg:
            df = df[df["Aggregator"] == agg]
        if outlet:
            out = wb["Outlets"].set_index("Outlet code")
            ids = []
            for code, row in out.iterrows():
                if code == outlet:
                    ids += [row["Swiggy restaurant ID"], row["Zomato restaurant ID"]]
            df = df[df["Restaurant ID"].isin(ids)]
        return round(float(df[col].fillna(0).sum()), 2)

    if measure in ("invoiced", "paid", "outstanding", "overdue", "gst_on_purchases"):
        df = wb["Purchase invoices"].copy()
        df["due"] = pd.to_datetime(df["Due date"])
        as_of = pd.Timestamp("2026-11-30")
        od = (as_of - df["due"]).dt.days
        if month:
            keep = df["Invoice date"].map(_pmonth) == month
            df = df[keep]
            od = od[df.index]
        if outlet:
            df = df[df["Bill to"].map(lambda x: ALIAS.get(str(x).strip().lower())) == outlet]
            od = od[df.index]
        if filters.get("vendor"):
            df = df[df["Vendor name (as on bill)"] == filters["vendor"]]
            od = od[df.index]
        if filters.get("category"):
            df = df[df["Category"] == filters["category"]]
            od = od[df.index]
        if measure == "invoiced":
            return round(float(df["Invoice total"].sum()), 2)
        if measure == "paid":
            return round(float(df["Amount paid"].sum()), 2)
        if measure == "outstanding":
            return round(float(df["Balance due"].sum()), 2)
        if measure == "overdue":
            return round(float(df.loc[od > 0, "Balance due"].sum()), 2)
        return round(float((df["CGST"].fillna(0) + df["SGST"].fillna(0) + df["IGST"].fillna(0)).sum()), 2)

    if measure in ("catering_billed", "catering_received", "catering_outstanding"):
        df = wb["Catering invoices"]
        if month:
            df = df[_month(df["Event date"]) == month]
        col = {"catering_billed": "Invoice total", "catering_received": "Amount received",
               "catering_outstanding": "Balance"}[measure]
        return round(float(df[col].sum()), 2)

    if measure == "petty_cash":
        df = wb["Petty cash"]
        if month:
            df = df[_month(df["Date"]) == month]
        return round(float(df["Amount"].sum()), 2)

    if measure == "cash_variance":
        df = wb["Cash-UPI variance"]
        if month:
            df = df[_month(df["Date"]) == month]
        return round(float(df["Net difference"].sum()), 2)

    if measure in ("bank_deposits", "bank_withdrawals"):
        df = wb["Bank statement"]
        if month:
            df = df[_month(df["Txn date"]) == month]
        col = "Deposit (Cr)" if measure == "bank_deposits" else "Withdrawal (Dr)"
        return round(float(df[col].fillna(0).sum()), 2)

    raise KeyError(f"no independent check implemented for {measure}")


def check(measure: str, filters: dict, claimed: float, label: str | None = None,
          tolerance: float = 0.5) -> dict:
    """Compare an engine number against the independent recomputation."""
    try:
        ref = recompute(measure, filters)
    except KeyError as exc:
        return {"label": label or f"{measure} recomputed", "pass": None, "detail": str(exc),
                "expected": None, "actual": None}
    ok = abs(ref - claimed) <= tolerance
    return {
        "label": label or "Independent recomputation from the workbook",
        "expected": ref,
        "actual": round(claimed, 2),
        "pass": bool(ok),
        "detail": ("pandas over the raw sheet agrees with the SQL result"
                   if ok else "the two implementations disagree, treat the number as unconfirmed"),
    }

"""
Semantic layer: the only place that knows how a business measure maps to SQL.

A question is compiled into a *spec* (measure, dimension, filters). This module
turns a spec into one parameter-free SQL statement plus the provenance needed to
show a reader where the number came from. No language model touches the numbers.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import duckdb

ROOT_DB = None


@dataclass
class Measure:
    key: str
    label: str
    table: str
    expr: str
    sheets: list[str]
    unit: str = "inr"
    dims: list[str] = field(default_factory=lambda: ["outlet", "month"])
    note: str = ""


M = {
    # ---- POS / daily sales
    "net_sales": Measure("net_sales", "Net sales", "daily_sales", "SUM(d.net_sales)",
                         ["Daily sales"], dims=["outlet", "month", "channel", "day"]),
    "gross_sales": Measure("gross_sales", "Gross sales", "daily_sales", "SUM(d.gross_sales)",
                           ["Daily sales"], dims=["outlet", "month", "channel", "day"]),
    "discounts": Measure("discounts", "Discounts given", "daily_sales", "SUM(d.discounts)",
                         ["Daily sales"], dims=["outlet", "month", "channel"]),
    "loyalty": Measure("loyalty", "Loyalty points redeemed", "daily_sales", "SUM(d.loyalty)",
                       ["Daily sales"], dims=["outlet", "month", "channel"]),
    "orders": Measure("orders", "Orders", "daily_sales", "SUM(d.orders)",
                      ["Daily sales"], unit="count", dims=["outlet", "month", "channel", "day"]),
    "gst_collected": Measure("gst_collected", "GST collected on sales", "daily_sales", "SUM(d.gst)",
                             ["Daily sales"], dims=["outlet", "month", "channel"]),
    "pos_commission": Measure("pos_commission", "Aggregator commission (POS view)", "daily_sales",
                              "SUM(d.commission)", ["Daily sales"], dims=["outlet", "month", "channel"]),
    "pos_penalties": Measure("pos_penalties", "Aggregator penalties (POS view)", "daily_sales",
                             "SUM(d.penalties)", ["Daily sales"], dims=["outlet", "month", "channel"]),
    "cash_sales": Measure("cash_sales", "Cash collected at POS", "daily_sales", "SUM(d.cash)",
                          ["Daily sales"], dims=["outlet", "month", "channel"]),
    "upi_sales": Measure("upi_sales", "UPI collected at POS", "daily_sales", "SUM(d.upi)",
                         ["Daily sales"], dims=["outlet", "month", "channel"]),
    "card_sales": Measure("card_sales", "Card collected at POS", "daily_sales", "SUM(d.card)",
                          ["Daily sales"], dims=["outlet", "month", "channel"]),
    # ---- aggregator settlement statements
    "payout_expected": Measure("payout_expected", "Payout expected", "payouts",
                               "SUM(p.payout_expected)", ["Aggregator payouts"],
                               dims=["aggregator", "outlet", "month"]),
    "payout_received": Measure("payout_received", "Payout actually received", "payouts",
                               "SUM(COALESCE(p.amount_received,0))", ["Aggregator payouts"],
                               dims=["aggregator", "outlet", "month"]),
    "payout_short": Measure("payout_short", "Short / not received", "payouts",
                            "SUM(COALESCE(p.payout_expected,0)-COALESCE(p.amount_received,0))",
                            ["Aggregator payouts"], dims=["aggregator", "outlet", "month", "status"]),
    "net_order_value": Measure("net_order_value", "Aggregator net order value", "payouts",
                               "SUM(p.net_order_value)", ["Aggregator payouts"],
                               dims=["aggregator", "outlet", "month"]),
    "agg_commission": Measure("agg_commission", "Commission charged by aggregator", "payouts",
                              "SUM(p.commission)", ["Aggregator payouts"],
                              dims=["aggregator", "outlet", "month"]),
    "agg_gst_on_commission": Measure("agg_gst_on_commission", "GST on aggregator commission", "payouts",
                                     "SUM(p.gst_on_commission)", ["Aggregator payouts"],
                                     dims=["aggregator", "outlet", "month"]),
    "agg_penalties": Measure("agg_penalties", "Penalties charged by aggregator", "payouts",
                             "SUM(p.penalties)", ["Aggregator payouts"],
                             dims=["aggregator", "outlet", "month"]),
    "agg_ads": Measure("agg_ads", "Ads / promotions charged", "payouts", "SUM(p.ads)",
                       ["Aggregator payouts"], dims=["aggregator", "outlet", "month"]),
    "agg_tds": Measure("agg_tds", "TDS 194-O withheld", "payouts", "SUM(p.tds)",
                       ["Aggregator payouts"], dims=["aggregator", "outlet", "month"]),
    # ---- purchases / payables
    "invoiced": Measure("invoiced", "Purchases invoiced", "purchases", "SUM(pu.invoice_total)",
                        ["Purchase invoices"], dims=["vendor", "outlet", "month", "category"]),
    "paid": Measure("paid", "Paid to vendors", "purchases", "SUM(pu.amount_paid)",
                    ["Purchase invoices"], dims=["vendor", "outlet", "month", "category"]),
    "outstanding": Measure("outstanding", "Outstanding payable", "purchases", "SUM(pu.balance_due)",
                           ["Purchase invoices", "Vendor payables"],
                           dims=["vendor", "outlet", "category", "bucket"]),
    "overdue": Measure("overdue", "Overdue payable", "purchases",
                       "SUM(CASE WHEN pu.bucket IN ('1-30','31-60','61-90','90+') THEN pu.balance_due ELSE 0 END)",
                       ["Purchase invoices", "Vendor payables"],
                       dims=["vendor", "outlet", "category", "bucket"]),
    "gst_on_purchases": Measure("gst_on_purchases", "Input GST on purchases", "purchases",
                                "SUM(pu.cgst+pu.sgst+pu.igst)", ["Purchase invoices"],
                                dims=["vendor", "outlet", "month", "category"]),
    # ---- catering
    "catering_billed": Measure("catering_billed", "Catering billed", "catering",
                               "SUM(c.invoice_total)", ["Catering invoices"],
                               dims=["client", "outlet", "month"]),
    "catering_received": Measure("catering_received", "Catering collected", "catering",
                                 "SUM(c.amount_received)", ["Catering invoices"],
                                 dims=["client", "outlet", "month"]),
    "catering_outstanding": Measure("catering_outstanding", "Catering receivable", "catering",
                                    "SUM(c.balance)", ["Catering invoices"],
                                    dims=["client", "outlet", "month", "bucket"]),
    # ---- cash & bank
    "petty_cash": Measure("petty_cash", "Petty cash spent", "petty_cash", "SUM(pc.amount)",
                          ["Petty cash"], dims=["outlet", "month", "cashier"]),
    "cash_variance": Measure("cash_variance", "Cash + UPI variance", "cash_variance",
                             "SUM(cv.net_diff)", ["Cash-UPI variance"],
                             dims=["outlet", "month", "cashier"]),
    "bank_deposits": Measure("bank_deposits", "Money in (bank credits)", "bank_stmt",
                             "SUM(b.deposit)", ["Bank statement"],
                             dims=["category", "outlet", "month"]),
    "bank_withdrawals": Measure("bank_withdrawals", "Money out (bank debits)", "bank_stmt",
                                "SUM(b.withdrawal)", ["Bank statement"],
                                dims=["category", "outlet", "month"]),
}

TABLE_ALIAS = {
    "daily_sales": "d", "payouts": "p", "purchases": "pu", "catering": "c",
    "petty_cash": "pc", "cash_variance": "cv", "bank_stmt": "b",
}

# dimension -> SQL expression, per table where it differs
DIM_EXPR = {
    "outlet": {
        "daily_sales": "d.outlet", "payouts": "p.outlet_code", "purchases": "pu.bill_to_raw",
        "catering": "c.billed_by_raw", "petty_cash": "pc.outlet_raw",
        "cash_variance": "cv.outlet_raw", "bank_stmt": "b.outlet_code",
    },
    "month": {t: f"{a}.month" for t, a in TABLE_ALIAS.items()},
    "channel": {"daily_sales": "d.channel"},
    "aggregator": {"payouts": "p.aggregator", "daily_sales": "d.channel"},
    "vendor": {"purchases": "pu.vendor_name_raw"},
    "category": {"purchases": "pu.category", "bank_stmt": "b.category", "vendors": "v.category"},
    "bucket": {"purchases": "pu.bucket", "catering": "c.bucket"},
    "cashier": {"petty_cash": "pc.cashier", "cash_variance": "cv.cashier"},
    "day": {"daily_sales": "d.date"},
    "status": {"payouts": "p.status"},
    "client": {"catering": "c.client"},
}

FILTER_SQL = {
    "month": lambda t, a, v: f"{a}.month = '{v}'",
    "outlet": lambda t, a, v: {
        "daily_sales": f"d.outlet_code = '{v}'",
        "payouts": f"p.outlet_code = '{v}'",
        "purchases": f"pu.location_code = '{v}'",
        "catering": f"c.outlet_code = '{v}'",
        "petty_cash": f"pc.outlet_code = '{v}'",
        "cash_variance": f"cv.outlet_code = '{v}'",
        "bank_stmt": f"b.outlet_code = '{v}'",
    }[t],
    "channel": lambda t, a, v: f"{a}.channel = '{v}'",
    "aggregator": lambda t, a, v: (f"p.aggregator = '{v}'" if t == "payouts" else f"d.channel = '{v}'"),
    "vendor": lambda t, a, v: f"pu.vendor_name_raw = '{v}'",
    "vendor_id": lambda t, a, v: f"pu.vendor_id = '{v}'",
    "category": lambda t, a, v: f"{a}.category = '{v}'",
    "status": lambda t, a, v: f"p.status = '{v}'",
    "client": lambda t, a, v: f"c.client = '{v}'",
    "aggregator_only": lambda t, a, v: f"{a}.channel IN ('Swiggy','Zomato')",
}

BUCKETS = ["not due", "1-30", "31-60", "61-90", "90+"]


def connect(db_path):
    global ROOT_DB
    ROOT_DB = duckdb.connect(str(db_path), read_only=True)
    return ROOT_DB


def _where(measure: Measure, filters: dict) -> tuple[str, dict]:
    clauses, used = [], {}
    t, a = measure.table, TABLE_ALIAS[measure.table]
    for k, v in filters.items():
        if v is None:
            continue
        fn = FILTER_SQL.get(k)
        if not fn:
            continue
        try:
            clauses.append(fn(t, a, v))
            used[k] = v
        except KeyError:
            continue
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", used


def build(measure_key: str, dim: str | None = None, filters: dict | None = None,
          order: str = "desc", limit: int = 20):
    """Return (sql, meta). meta carries everything the UI needs to explain it."""
    m = M[measure_key]
    filters = filters or {}
    where, used = _where(m, filters)
    t, a = m.table, TABLE_ALIAS[m.table]
    if dim:
        expr = DIM_EXPR.get(dim, {}).get(t)
        if not expr:
            raise ValueError(f"cannot break {measure_key} down by {dim}")
        direction = "ASC" if order == "asc" else "DESC"
        sql = (f"SELECT {expr} AS label, ROUND({m.expr},2) AS value, COUNT(*) AS rows_used "
               f"FROM {t} {a}{where} GROUP BY 1 ORDER BY value {direction} LIMIT {int(limit)}")
    else:
        sql = f"SELECT ROUND({m.expr},2) AS value, COUNT(*) AS rows_used FROM {t} {a}{where}"
    meta = {
        "measure": measure_key,
        "measure_label": m.label,
        "table": t,
        "sheets": m.sheets,
        "dim": dim,
        "filters": used,
        "sql": sql,
        "unit": m.unit,
        "note": m.note,
    }
    return sql, meta


def run(sql: str):
    return ROOT_DB.execute(sql).fetchdf()


def scalar(measure_key: str, filters: dict | None = None) -> tuple[float, int]:
    sql, meta = build(measure_key, None, filters)
    df = run(sql)
    val = df.iloc[0]["value"]
    return (0.0 if val is None else float(val)), int(df.iloc[0]["rows_used"])


def series(measure_key: str, dim: str, filters: dict | None = None,
           order: str = "desc", limit: int = 20):
    sql, meta = build(measure_key, dim, filters, order, limit)
    df = run(sql)
    return [{"label": r["label"], "value": float(r["value"] or 0), "rows": int(r["rows_used"])}
            for _, r in df.iterrows()], meta


# ------------------------------------------------------------------ formatting
def inr(x: float, compact: bool = False) -> str:
    """Indian grouping, with an optional lakh/crore short form."""
    if x is None:
        return "-"
    neg = x < 0
    x = abs(float(x))
    if compact:
        if x >= 1e7:
            s = f"{x/1e7:.2f} Cr"
        elif x >= 1e5:
            s = f"{x/1e5:.2f} L"
        elif x >= 1000:
            s = f"{x/1000:.1f}K"
        else:
            s = f"{x:.0f}"
        return ("-" if neg else "") + "₹" + s
    whole = f"{x:,.2f}".split(".")
    digits = whole[0].replace(",", "")
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        digits = ",".join(parts) + "," + tail
    out = digits + "." + whole[1]
    return ("-" if neg else "") + "₹" + out


def num(x: float) -> str:
    if x is None:
        return "-"
    return f"{int(round(x)):,}".replace(",", ",")

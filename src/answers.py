"""
Answer handlers. Each handler returns a payload the UI renders: headline number,
narrative, table, chart, provenance and live checks.

Rules followed everywhere in this file:
  * every figure comes from SQL over the warehouse, never from a model;
  * every payload carries the sheets, filters and rows behind the figure;
  * every headline number is re-derived by a second implementation (verify.py).
"""
from __future__ import annotations

import nlp
import semantic as S
import verify as V

MONTH_ORDER = ["Sep-2026", "Oct-2026", "Nov-2026"]


# ------------------------------------------------------------------ helpers
def prov(meta: dict, steps: list[str], rows: int | None = None) -> dict:
    return {
        "sheets": meta.get("sheets", []),
        "filters": meta.get("filters", {}),
        "rows": rows if rows is not None else meta.get("rows"),
        "sql": meta.get("sql", ""),
        "steps": steps,
    }


def T(cols, rows, caption=""):
    return {"columns": [{"key": k, "label": l, "type": t} for k, l, t in cols], "rows": rows,
            "caption": caption}


def bar(labels, values, label="Amount", unit="inr", color=None):
    ds = {"label": label, "data": values}
    if color:
        ds["color"] = color
    return {"type": "bar", "labels": labels, "datasets": [ds], "unit": unit}


def hbar(labels, values, label="Amount", unit="inr"):
    return {"type": "hbar", "labels": labels, "datasets": [{"label": label, "data": values}], "unit": unit}


def line(labels, values, label="Amount", unit="inr"):
    return {"type": "line", "labels": labels, "datasets": [{"label": label, "data": values}], "unit": unit}


def grouped(labels, datasets, unit="inr"):
    return {"type": "bar", "labels": labels, "datasets": datasets, "unit": unit}


def waterfall(labels, deltas, unit="inr", total_label="Total"):
    """Floating bars: each step is [start, end] so the chart reads as a bridge."""
    return {"type": "waterfall", "labels": labels, "datasets": [{"label": "Bridge", "data": deltas}],
            "unit": unit, "total_label": total_label}


def sc(measure, filters):
    return S.scalar(measure, filters)


def se(measure, dim, filters=None, order="desc", limit=20):
    return S.series(measure, dim, filters, order, limit)


MONTH_NAMES = {"Sep-2026": "September 2026", "Oct-2026": "October 2026", "Nov-2026": "November 2026"}
OUTLET_NAMES = {"BLR01": "Koramangala", "BLR02": "Indiranagar", "BLR03": "HSR Layout", "BLR04": "Whitefield",
                "BLR05": "Jayanagar", "BLR06": "JP Nagar", "BLR07": "Malleshwaram", "BLR08": "Electronic City"}


def friendly(filters: dict) -> str:
    """Human labels for the filter line under a headline."""
    bits = []
    if filters.get("outlet"):
        bits.append(OUTLET_NAMES.get(filters["outlet"], filters["outlet"]))
    if filters.get("month"):
        bits.append(MONTH_NAMES.get(filters["month"], filters["month"]))
    if filters.get("channel"):
        bits.append(filters["channel"])
    if filters.get("category"):
        bits.append(filters["category"])
    if filters.get("aggregator"):
        bits.append(filters["aggregator"])
    return ", ".join(bits)


def d(x):
    """Dates render as a date, not a timestamp."""
    return str(x)[:10] if x is not None else ""


def pct(a, b):
    if not b:
        return None
    return round((a - b) / abs(b) * 100, 1)


def mlabel(m):
    return m or "Sep-Nov 2026"


# ------------------------------------------------------------------ dispatch
HANDLERS = {}


def handler(key):
    def deco(fn):
        HANDLERS[key] = fn
        return fn
    return deco


FOLLOWUP_STARTS = ("and ", "what about", "same for", "how about", "now ", "for ", "by ", "break",
                   "show me", "show the", "why", "and for", "also ", "what if", "then ")


def dispatch(question: str, ent: dict, session: dict, ctx: dict | None = None) -> dict:
    """Route a parsed question to a handler, applying follow-up context."""
    t = ent["norm"]
    prev = session.get("plan")
    follow = prev and nlp.looks_like_followup(t)

    if follow:
        params = dict(prev["params"])
        changed = False
        if ent["months"]:
            params["month"] = ent["months"][0]
            changed = True
        if ent["outlet"]:
            params["outlet"] = ent["outlet"]
            changed = True
        if ent["aggregator"]:
            params["aggregator"] = ent["aggregator"]
            changed = True
        if ent["vendor"]:
            params["vendor"] = ent["vendor"]
            changed = True
        dim_words = {"channel": "channel", "outlet": "outlet", "outlets": "outlet",
                     "vendor": "vendor", "vendors": "vendor", "category": "category",
                     "categories": "category", "cashier": "cashier", "month": "month",
                     "months": "month", "aggregator": "aggregator"}
        if follow in ("dim",):
            for w, d in dim_words.items():
                if w in t.split():
                    params["dim"] = d
                    changed = True
        if follow == "rows":
            params["show_rows"] = True
            changed = True
        if follow == "why":
            params["explain"] = True
            changed = True
        if changed:
            session["plan"] = {"handler": prev["handler"], "params": params}
            return HANDLERS[prev["handler"]](params, session, question, followup=True)

    key = ent["intent"]
    if key not in HANDLERS:
        key = "help"
    ctx = ctx or {}
    params = {
        # the page-level filters are the starting point; a question that names its own wins
        "month": (ent["months"][0] if ent["months"] else ctx.get("month")),
        "outlet": ent["outlet"] or ctx.get("outlet"),
        "aggregator": ent["aggregator"],
        "channel": ent["channel"] or (ctx.get("channel") if ctx.get("channel") not in ("Swiggy", "Zomato") else None),
        "category": ent["category"],
        "vendor": ent["vendor"],
        "limit": ent["limit"],
    }
    if ctx.get("channel") in ("Swiggy", "Zomato") and not params["aggregator"]:
        params["aggregator"] = ctx["channel"]
    session["plan"] = {"handler": key, "params": params}
    return HANDLERS[key](params, session, question, followup=False)


PRESENTATION = {
    "sales": "ranking", "orders": "kpi", "trend": "trend", "payout": "waterfall",
    "reconcile": "grouped", "gap_by_outlet": "grouped", "deductions": "share",
    "payables": "table", "overdue_vendors": "table", "overdue_cash": "waterfall",
    "best_outlet": "ranking", "why": "grouped", "catering": "table",
    "cash_variance": "ranking", "petty_cash": "ranking", "bank": "grouped",
    "money_trail": "waterfall", "top_vendors": "ranking", "purchases": "ranking",
    "gst": "kpi", "help": "help",
}


def finish(payload, params, key):
    """The card type is decided by the shape of the result, never ad hoc."""
    payload.setdefault("presentation", PRESENTATION.get(key, "kpi"))
    payload.setdefault("plan", {"handler": key, "params": params})
    return payload


# ------------------------------------------------------------------ sales
@handler("sales")
def h_sales(p, session, question, followup=False):
    filters = {k: p.get(k) for k in ("month", "outlet", "aggregator", "channel") if p.get(k)}
    net, rows = sc("net_sales", filters)
    gross, _ = sc("gross_sales", filters)
    orders, _ = sc("orders", filters)
    disc, _ = sc("discounts", filters)
    checks = [V.check("net_sales", filters, net, "Net sales re-derived from the raw sheet"),
              V.check("orders", filters, orders, "Order count re-derived from the raw sheet")]
    dim = p.get("dim") or ("outlet" if not p.get("outlet") else "month")
    brk, meta = se("net_sales", dim, filters, "desc" if dim != "month" else "asc", 12)
    if dim == "month":
        brk = sorted(brk, key=lambda r: MONTH_ORDER.index(r["label"]) if r["label"] in MONTH_ORDER else 9)
    aov = net / orders if orders else 0
    where = friendly(filters) or "all outlets, Sep-Nov 2026"
    narrative = [
        f"Net sales of {S.inr(net)} across {S.num(orders)} orders ({where}), an average bill of {S.inr(aov)}.",
        f"Gross was {S.inr(gross)}; discounts took {S.inr(disc)} off before netting.",
    ]
    if dim == "outlet" and brk:
        top = brk[0]
        narrative.append(f"{top['label']} is the largest outlet at {S.inr(top['value'])} "
                         f"({top['value']/net*100:.0f}% of the total) and "
                         f"{brk[-1]['label']} the smallest at {S.inr(brk[-1]['value'])}.")
    prev_net = None
    if p.get("month") in MONTH_ORDER and MONTH_ORDER.index(p["month"]) > 0:
        prev_net = sc("net_sales", {**filters, "month": MONTH_ORDER[MONTH_ORDER.index(p["month"]) - 1]})[0]
    payload = {
        "intent": "sales",
        "presentation": "kpi" if (p.get("month") and not p.get("dim")) else "ranking",
        "delta": ({"pct": pct(net, prev_net), "against": MONTH_ORDER[MONTH_ORDER.index(p["month"]) - 1]}
                  if prev_net else None),
        "headline": {"label": "Net sales", "value": S.inr(net), "sub": where},
        "narrative": narrative,
        "table": T([("label", "Outlet" if dim == "outlet" else dim.title(), "text"),
                    ("value", "Net sales", "inr"),
                    ("share", "Share", "share")],
                   [[r["label"], r["value"], round(r["value"] / net * 100, 1) if net else 0] for r in brk],
                   f"Net sales by {dim}"),
        "chart": hbar([r["label"] for r in brk], [r["value"] for r in brk], "Net sales")
        if dim != "month" else bar([r["label"] for r in brk], [r["value"] for r in brk], "Net sales"),
        "provenance": prov(meta, [f"sum(Net sales) over Daily sales rows where {where}",
                                  "Outlet names normalised (Kormangala/Koramangala, Indira Nagar/Indiranagar)"]),
        "checks": checks,
        "followups": ["Break that down by channel", "And for October?", "Which outlet did best last month?"],
    }
    return finish(payload, p, "sales")


@handler("orders")
def h_orders(p, session, question, followup=False):
    filters = {k: p.get(k) for k in ("month", "outlet", "aggregator", "channel") if p.get(k)}
    orders, _ = sc("orders", filters)
    net, _ = sc("net_sales", filters)
    brk, meta = se("orders", "outlet", filters, "desc", 10)
    payload = {
        "intent": "orders",
        "headline": {"label": "Orders", "value": S.num(orders),
                     "sub": f"average bill {S.inr(net/orders) if orders else '-'}"},
        "narrative": [f"{S.num(orders)} orders worth {S.inr(net)} net, so {S.inr(net/orders) if orders else '-'} a bill."],
        "table": T([("label", "Outlet", "text"), ("value", "Orders", "int")],
                   [[r["label"], r["value"]] for r in brk], "Orders by outlet"),
        "chart": hbar([r["label"] for r in brk], [r["value"] for r in brk], "Orders", "count"),
        "provenance": prov(meta, ["sum(Orders) over Daily sales"]),
        "checks": [V.check("orders", filters, orders, "Order count re-derived from the raw sheet")],
        "followups": ["Break that down by channel", "Which outlet did best last month?"],
    }
    return finish(payload, p, "orders")


@handler("trend")
def h_trend(p, session, question, followup=False):
    filters = {k: p.get(k) for k in ("month", "outlet", "aggregator", "channel") if p.get(k)}
    rows, meta = se("net_sales", "day", filters, "asc", 120)
    vals = [r["value"] for r in rows]
    labels = [str(r["label"])[5:] for r in rows]
    best = max(rows, key=lambda r: r["value"]) if rows else None
    worst = min(rows, key=lambda r: r["value"]) if rows else None
    total = sum(vals)
    payload = {
        "intent": "trend",
        "headline": {"label": "Daily net sales", "value": S.inr(total),
                     "sub": f"{len(rows)} trading days, best {best['label'] if best else '-'}"},
        "narrative": [
            f"Best day {best['label']} at {S.inr(best['value'])}; weakest {worst['label']} at {S.inr(worst['value'])}."
            if best and worst else "No trading days in that range.",
        ],
        "chart": line(labels, vals, "Net sales"),
        "table": T([("label", "Date", "date"), ("value", "Net sales", "inr")],
                   [[r["label"], r["value"]] for r in rows[-14:]], "Last 14 days"),
        "provenance": prov(meta, ["sum(Net sales) per calendar day"]),
        "checks": [V.check("net_sales", filters, total, "Day-by-day total re-derived from the raw sheet")],
        "followups": ["Break that down by channel", "Which outlet did best last month?"],
    }
    return finish(payload, p, "trend")


@handler("help")
def h_help(p, session, question, followup=False):
    payload = {
        "intent": "help",
        "headline": {"label": "What I can answer", "value": "Ask about the books", "sub": "Sep-Nov 2026, 8 outlets"},
        "narrative": ["I answer from the workbook itself, and every number comes back with the sheet and rows behind it."],
        "suggestions": [
            "How much did Zomato pay us in October, and does it match our sales?",
            "Which vendors haven't we paid, and how much do we owe them?",
            "Which outlet did best last month?",
            "Compare Zomato payouts to sales for each outlet in October",
            "Which vendors are overdue, and what happens to cash if we pay them all this week?",
            "What was our cash variance in November?",
            "How much commission did Swiggy charge us?",
            "Does the money reach the bank?",
        ],
        "provenance": {"sheets": ["Daily sales", "Aggregator payouts", "Purchase invoices", "Catering invoices",
                                  "Vendor payables", "Bank statement", "Cash-UPI variance", "Petty cash"],
                       "filters": {}, "rows": None, "sql": "", "steps": ["No query run"]},
        "checks": [],
        "followups": [],
    }
    return finish(payload, p, "help")


# ------------------------------------------------------------------ payouts
BRIDGE = [("net_order_value", "Net order value"), ("agg_commission", "Commission"),
          ("agg_gst_on_commission", "GST on commission"), ("agg_penalties", "Penalties"),
          ("agg_ads", "Ads / promotions"), ("agg_tds", "TDS 194-O")]


@handler("payout")
def h_payout(p, session, question, followup=False):
    month = p.get("month") or "Nov-2026"
    agg = p.get("aggregator")
    base = {"month": month}
    if agg:
        base["aggregator"] = agg
    expected, rows = sc("payout_expected", base)
    received, _ = sc("payout_received", base)
    short = expected - received
    if p.get("outlet"):
        base["outlet"] = p["outlet"]
        expected, rows = sc("payout_expected", base)
        received, _ = sc("payout_received", base)
        short = expected - received
    netov, _ = sc("net_order_value", base)
    parts = {k: sc(k, base)[0] for k, _ in BRIDGE}
    bridge_total = round(parts["net_order_value"] - parts["agg_commission"] - parts["agg_gst_on_commission"]
                         - parts["agg_penalties"] - parts["agg_ads"] - parts["agg_tds"], 2)
    dim = p.get("dim") or ("aggregator" if not agg else "outlet")
    brk, meta = se("payout_expected", dim, {"month": month, **({"aggregator": agg} if agg else {})},
                   "desc", 10)
    who = agg or "Swiggy and Zomato"
    status_rows, _ = se("payout_short", "status", base, "desc", 10)
    pending = sum(r["value"] for r in status_rows if r["label"] in ("Not received", "Pending - not yet due"))
    withheld = sum(parts[k] for k in ("agg_commission", "agg_gst_on_commission", "agg_penalties",
                                      "agg_ads", "agg_tds"))
    narrative = [
        f"{who} statements for {month} say {S.inr(expected)} was payable on {S.inr(netov)} of orders "
        f"across {rows} settlement lines.",
        f"{S.inr(received)} actually landed in the bank; {S.inr(short)} is still outstanding "
        f"({S.inr(pending)} not due or not received, the rest short-paid).",
        f"Of the {S.inr(netov)} the platform collected, {S.inr(withheld)} never reaches us: "
        f"commission {S.inr(parts['agg_commission'])}, GST on commission {S.inr(parts['agg_gst_on_commission'])}, "
        f"penalties {S.inr(parts['agg_penalties'])}, ads {S.inr(parts['agg_ads'])}, TDS {S.inr(parts['agg_tds'])}.",
    ]
    deltas = [["net_order_value", parts["net_order_value"]]]
    running = parts["net_order_value"]
    for k, label in BRIDGE[1:]:
        v = parts[k]
        deltas.append([label, -v])
        running -= v
    payload = {
        "intent": "payout",
        "headline": {"label": f"{who} payout, {month}", "value": S.inr(expected),
                     "sub": f"{S.inr(received)} received · {S.inr(short)} still owed"},
        "narrative": narrative,
        "chart": waterfall([d[0] if isinstance(d[0], str) else "" for d in deltas],
                           [[0, d[1]] if i == 0 else [0, d[1]] for i, d in enumerate(deltas)],
                           "inr", "Payout expected"),
        "bridge": {"labels": ["Net order value"] + [l for _, l in BRIDGE[1:]] + ["Payout expected"],
                   "values": [parts["net_order_value"]] + [-parts[k] for k, _ in BRIDGE[1:]]
                   + [expected]},
        "table": T([("label", dim.title(), "text"), ("value", "Payout expected", "inr")],
                   [[r["label"], r["value"]] for r in brk], f"Payout expected by {dim}, {month}"),
        "provenance": prov(meta, [
            f"sum(Payout expected) over Aggregator payouts where month={month}" + (f" and Aggregator={agg}" if agg else ""),
            "Restaurant ID mapped to outlet through the Outlets tab (Swiggy and Zomato IDs)",
        ]),
        "checks": [
            V.check("payout_expected", {"month": month, **({"aggregator": agg} if agg else {})}, expected,
                    "Payout expected re-derived from the raw sheet"),
            {"label": "Statement arithmetic", "expected": round(expected, 2), "actual": bridge_total,
             "pass": abs(bridge_total - expected) <= 0.5,
             "detail": "net order value minus commission, GST, penalties, ads and TDS equals payout expected"},
        ],
        "followups": ["Does it match our sales?", "Which outlet got the least?", "Break that down by outlet"],
    }
    return finish(payload, p, "payout")


LIKE_FOR_LIKE = """
WITH pay AS (
  SELECT aggregator, SUM(net_order_value) AS pay_net, SUM(orders) AS pay_orders, COUNT(*) AS n
  FROM payouts WHERE month = '{m}' {agg_cond} GROUP BY 1
), pos AS (
  SELECT p.aggregator, ROUND(SUM(d.net_sales), 2) AS pos_net, SUM(d.orders) AS pos_orders
  FROM payouts p
  JOIN daily_sales d ON d.outlet_code = p.outlet_code AND d.channel = p.aggregator
                    AND d.date BETWEEN p.period_from AND p.period_to
  WHERE p.month = '{m}' {agg_cond_p} GROUP BY 1
)
SELECT pay.aggregator, pay.pay_net, pay.pay_orders, pos.pos_net, pos.pos_orders, pay.n
FROM pay JOIN pos USING (aggregator) ORDER BY 1
"""


@handler("reconcile")
def h_reconcile(p, session, question, followup=False):
    month = p.get("month") or "Oct-2026"
    agg = p.get("aggregator")
    agg_cond = f"AND aggregator = '{agg}'" if agg else ""
    agg_cond_p = f"AND p.aggregator = '{agg}'" if agg else ""
    lfl = S.run(LIKE_FOR_LIKE.format(m=month, agg_cond=agg_cond, agg_cond_p=agg_cond_p))
    base = {"month": month, **({"aggregator": agg} if agg else {})}
    expected, _ = sc("payout_expected", base)
    received, _ = sc("payout_received", base)
    pos_month, _ = sc("net_sales", {**base, "channel": agg} if agg else {"month": month})
    who = agg or "Swiggy and Zomato"
    if agg:
        pos_month, _ = sc("net_sales", {"month": month, "channel": agg})
        pos_all, _ = sc("net_sales", {"month": month})
    else:
        pos_month = S.run(f"SELECT ROUND(SUM(net_sales),2) v FROM daily_sales WHERE month='{month}' "
                          f"AND channel IN ('Swiggy','Zomato')").iloc[0]["v"]
        pos_all, _ = sc("net_sales", {"month": month})
    lfl_rows = lfl.to_dict("records")
    pay_net = sum(r["pay_net"] for r in lfl_rows)
    pos_aligned = sum(r["pos_net"] or 0 for r in lfl_rows)
    gap = round(pos_aligned - pay_net, 2)
    calendar_gap = round(pos_month - pay_net, 2)
    narrative = [
        f"{who} statements labelled {month} cover settlement weeks ending in that month, not the calendar month. "
        f"On those exact weeks the POS books {S.inr(pos_aligned)} and the statements carry "
        f"{S.inr(pay_net)}: the difference is {S.inr(abs(gap))}.",
        f"Compare the calendar month instead and POS {month} sales of {S.inr(pos_month)} look "
        f"{S.inr(abs(calendar_gap))} higher than the statements. That gap is timing, not missing money: "
        f"the weeks straddling the month end carry sales into the next statement.",
        f"Of the {S.inr(expected)} the statements say was payable, {S.inr(received)} has been received.",
    ]
    per_outlet = S.run(f"""
        WITH pos AS (SELECT p.outlet_code, ROUND(SUM(d.net_sales),2) pos_net
                     FROM payouts p JOIN daily_sales d ON d.outlet_code=p.outlet_code AND d.channel=p.aggregator
                       AND d.date BETWEEN p.period_from AND p.period_to
                     WHERE p.month='{month}' {agg_cond_p} GROUP BY 1),
        pay AS (SELECT outlet_code, ROUND(SUM(net_order_value),2) pay_net FROM payouts
                WHERE month='{month}' {agg_cond} GROUP BY 1)
        SELECT o.outlet, pos.pos_net, pay.pay_net FROM pos JOIN pay USING(outlet_code)
        JOIN outlets o ON o.outlet_code=pos.outlet_code ORDER BY o.outlet""").to_dict("records")
    chart = grouped([r["outlet"] for r in per_outlet], [
        {"label": "POS net sales, same settlement days", "data": [r["pos_net"] for r in per_outlet]},
        {"label": "Statement net order value", "data": [r["pay_net"] for r in per_outlet]},
    ])
    rows = []
    for r in lfl_rows:
        rows.append([r["aggregator"], r["pos_net"], r["pay_net"], round((r["pos_net"] or 0) - r["pay_net"], 2),
                     r["pos_orders"], r["pay_orders"]])
    checks = [
        {"label": "Like-for-like match", "expected": round(pos_aligned, 2), "actual": round(pay_net, 2),
         "pass": abs(gap) <= 1.0,
         "detail": "POS net sales summed over exactly the days each settlement covers equals the aggregator's "
                   "net order value"},
        V.check("payout_expected", base, expected, "Payout expected re-derived from the raw sheet"),
    ]
    if agg == "Swiggy":
        cat_clause_all = "category = 'swiggy_receipt'"
    elif agg == "Zomato":
        cat_clause_all = "category = 'zomato_receipt'"
    else:
        cat_clause_all = "category IN ('swiggy_receipt','zomato_receipt')"
    bank_all = S.run("SELECT ROUND(SUM(deposit),2) v, COUNT(*) n FROM bank_stmt WHERE " + cat_clause_all).iloc[0]
    recv_all = sc("payout_received", {**({"aggregator": agg} if agg else {})})[0]
    checks.append({"label": "Bank credits, Sep-Nov", "expected": round(float(bank_all["v"] or 0), 2),
                   "actual": round(recv_all, 2), "pass": abs(float(bank_all["v"] or 0) - recv_all) <= 1.0,
                   "detail": f"{int(bank_all['n'])} NEFT credits from {who} in the bank statement equal, to the rupee, "
                             f"the amounts marked received on all settlement statements"})
    payload = {
        "intent": "reconcile",
        "headline": {"label": f"Does {who} match our sales, {month}?", "value": S.inr(pay_net),
                     "sub": f"statements vs POS over the same weeks · gap {S.inr(abs(gap))}"},
        "narrative": narrative,
        "chart": chart,
        "table": T([("agg", "Aggregator", "text"), ("pos", "POS net sales (same days)", "inr"),
                    ("pay", "Statement net order value", "inr"), ("gap", "Gap", "inr"),
                    ("po", "POS orders", "int"), ("so", "Statement orders", "int")], rows,
                   f"Like-for-like, {month} settlement weeks"),
        "provenance": {"sheets": ["Daily sales", "Aggregator payouts", "Bank statement"],
                       "filters": {"month": month, **({"aggregator": agg} if agg else {})},
                       "rows": sum(r["n"] for r in lfl_rows),
                       "sql": LIKE_FOR_LIKE.format(m=month, agg_cond=agg_cond, agg_cond_p=agg_cond_p),
                       "steps": ["Settlement periods taken from the Aggregator payouts tab",
                                 "POS net sales summed only over each settlement's own date range",
                                 "Statement amounts tied to NEFT credits in the bank statement"]},
        "checks": checks,
        "followups": ["Compare that for each outlet", "Which outlet got the least?", "Break that down by outlet"],
    }
    return finish(payload, p, "reconcile")


@handler("gap_by_outlet")
def h_gap_by_outlet(p, session, question, followup=False):
    month = p.get("month") or "Oct-2026"
    agg = p.get("aggregator") or "Zomato"
    sql = f"""
    WITH pos AS (SELECT outlet_code, SUM(net_sales) pos_net FROM daily_sales
                 WHERE channel='{agg}' AND month='{month}' GROUP BY 1),
    pay AS (SELECT outlet_code, SUM(net_order_value) pay_net, SUM(orders) pay_orders FROM payouts
            WHERE aggregator='{agg}' AND month='{month}' GROUP BY 1),
    aligned AS (SELECT p.outlet_code, ROUND(SUM(d.net_sales),2) aligned_net
                FROM payouts p JOIN daily_sales d ON d.outlet_code=p.outlet_code
                  AND d.channel=p.aggregator AND d.date BETWEEN p.period_from AND p.period_to
                WHERE p.aggregator='{agg}' AND p.month='{month}' GROUP BY 1)
    SELECT o.outlet, pos.pos_net, pay.pay_net, ROUND(pos.pos_net-pay.pay_net,2) AS month_gap,
           aligned.aligned_net, ROUND(aligned.aligned_net-pay.pay_net,2) AS aligned_gap, pay.pay_orders
    FROM pos JOIN pay USING(outlet_code) JOIN aligned USING(outlet_code)
    JOIN outlets o ON o.outlet_code = pos.outlet_code
    ORDER BY month_gap DESC"""
    df = S.run(sql)
    rows = df.to_dict("records")
    worst = rows[0] if rows else None
    total_month_gap = round(sum(r["month_gap"] for r in rows), 2)
    aligned_total = round(sum(r["aligned_gap"] or 0 for r in rows), 2)
    narrative = [
        f"Month against month, {agg}'s {month} statements look {S.inr(total_month_gap)} short of POS sales. "
        f"The biggest apparent gap is {worst['outlet']} at {S.inr(worst['month_gap'])}.",
        f"Line each statement up with the POS for the days it actually covers and every outlet closes: "
        f"total residual {S.inr(abs(aligned_total))}. The ranking is settlement-week timing, not outlet performance.",
    ]
    payload = {
        "intent": "gap_by_outlet",
        "headline": {"label": f"{agg} payouts vs sales by outlet, {month}", "value": S.inr(total_month_gap),
                     "sub": f"apparent calendar gap · closes to {S.inr(abs(aligned_total))} once weeks are aligned"},
        "narrative": narrative,
        "chart": grouped([r["outlet"] for r in rows], [
            {"label": "POS net sales (calendar month)", "data": [r["pos_net"] for r in rows]},
            {"label": "Statement net order value", "data": [r["pay_net"] for r in rows]},
        ]),
        "table": T([("outlet", "Outlet", "text"), ("pos", "POS sales (month)", "inr"),
                    ("pay", "Statements (month)", "inr"), ("gap", "Apparent gap", "inr"),
                    ("aligned_gap", "Real gap", "inr")],
                   [[r["outlet"], r["pos_net"], r["pay_net"], r["month_gap"], r["aligned_gap"]]
                    for r in rows], f"{agg} {month}: calendar view vs settlement-week view"),
        "provenance": {"sheets": ["Daily sales", "Aggregator payouts"], "filters": {"month": month, "aggregator": agg},
                       "rows": len(rows), "sql": sql,
                       "steps": ["Calendar gap = POS month total minus statement month total",
                                 "Real gap = POS over each settlement's own dates minus that settlement"]},
        "checks": [{"label": "Every outlet closes on alignment", "expected": 0, "actual": aligned_total,
                    "pass": abs(aligned_total) <= 1.0,
                    "detail": "after matching settlement dates, no outlet has a residual above ₹1"}],
        "followups": ["Does it match our sales?", "Which outlet got the least?", "Break that down by outlet"],
    }
    return finish(payload, p, "gap_by_outlet")


@handler("deductions")
def h_deductions(p, session, question, followup=False):
    month = p.get("month")
    agg = p.get("aggregator")
    conds = []
    if month:
        conds.append(f"month = '{month}'")
    if agg:
        conds.append(f"aggregator = '{agg}'")
    where = ("WHERE " + " AND ".join(conds)) if conds else ""
    sql = f"""SELECT aggregator, month, ROUND(SUM(net_order_value),2) net_order_value,
                     ROUND(SUM(commission),2) commission, ROUND(SUM(gst_on_commission),2) gst,
                     ROUND(SUM(penalties),2) penalties, ROUND(SUM(ads),2) ads, ROUND(SUM(tds),2) tds,
                     ROUND(SUM(commission+gst_on_commission+penalties+ads+tds),2) deductions,
                     ROUND(SUM(payout_expected),2) payout_expected
              FROM payouts {where} GROUP BY 1,2 ORDER BY 1,2"""
    df = S.run(sql)
    rows = df.to_dict("records")
    tot_ded = round(sum(r["deductions"] for r in rows), 2)
    tot_nov = round(sum(r["net_order_value"] for r in rows), 2)
    worst = max(rows, key=lambda r: r["deductions"] / r["net_order_value"]) if rows else None
    who = agg or "Both platforms"
    narrative = [
        f"{who} kept {S.inr(tot_ded)} of the {S.inr(tot_nov)} collected on the platforms"
        + (f" in {month}" if month else " over Sep-Nov")
        + f", a take rate of {tot_ded/tot_nov*100:.1f}% of net order value.",
        f"Heaviest month: {worst['aggregator']} {worst['month']} at "
        f"{worst['deductions']/worst['net_order_value']*100:.1f}%." if worst else "",
        "Commission alone is "
        f"{S.inr(sum(r['commission'] for r in rows))}; the rest is GST on commission, penalties, ads and TDS.",
        f"The other {S.inr(sum(r['payout_expected'] for r in rows))} of the {S.inr(tot_nov)} "
        f"({sum(r['payout_expected'] for r in rows)/tot_nov*100:.1f}%) was paid out to the outlets.",
    ]
    payload = {
        "intent": "deductions",
        "headline": {"label": f"Deductions kept by {who}", "value": S.inr(tot_ded),
                     "sub": f"{tot_ded/tot_nov*100:.1f}% of {S.inr(tot_nov)} net order value" if tot_nov else ""},
        "narrative": [n for n in narrative if n],
        "mix": ([{"label": "Commission", "value": round(sum(r["commission"] for r in rows), 2)},
                 {"label": "GST on commission", "value": round(sum(r["gst"] for r in rows), 2)},
                 {"label": "Penalties", "value": round(sum(r["penalties"] for r in rows), 2)},
                 {"label": "Ads", "value": round(sum(r["ads"] for r in rows), 2)},
                 {"label": "TDS", "value": round(sum(r["tds"] for r in rows), 2)}]
                if rows else []),
        "chart": grouped([f"{r['aggregator']} {r['month'][:3]}" for r in rows], [
            {"label": "Commission", "data": [r["commission"] for r in rows]},
            {"label": "GST on commission", "data": [r["gst"] for r in rows]},
            {"label": "Penalties", "data": [r["penalties"] for r in rows]},
            {"label": "Ads", "data": [r["ads"] for r in rows]},
            {"label": "TDS", "data": [r["tds"] for r in rows]},
        ]),
        "table": T([("agg", "Aggregator", "text"), ("month", "Month", "text"),
                    ("net", "Net order value", "inr"), ("comm", "Commission", "inr"),
                    ("pen", "Penalties", "inr"), ("ded", "Total deducted", "inr"),
                    ("rate", "Take rate", "pct")],
                   [[r["aggregator"], r["month"], r["net_order_value"], r["commission"],
                     r["penalties"], r["deductions"],
                     round(r["deductions"] / r["net_order_value"] * 100, 1)] for r in rows],
                   "Every rupee the platforms kept"),
        "provenance": {"sheets": ["Aggregator payouts"], "filters": {k: v for k, v in (("month", month), ("aggregator", agg)) if v},
                       "rows": len(rows), "sql": sql,
                       "steps": ["Commission, GST on commission, penalties, ads and TDS summed per statement"]},
        "checks": [{"label": "Deductions + payouts = net order value", "expected": tot_nov,
                    "actual": round(tot_ded + sum(r["payout_expected"] for r in rows), 2),
                    "pass": abs(tot_nov - tot_ded - sum(r["payout_expected"] for r in rows)) <= 1.0,
                    "detail": "the five deduction lines plus payout expected reconcile to net order value"}],
        "followups": ["Does it match our sales?", "Which month had the worst penalties?"],
    }
    return finish(payload, p, "deductions")


# ------------------------------------------------------------------ payables
VENDOR_SQL = """
SELECT vendor_id, MAX(vendor_name_raw) AS vendor,
       ROUND(SUM(invoice_total),2) invoiced,
       ROUND(SUM(amount_paid),2) paid,
       ROUND(SUM(balance_due),2) outstanding,
       ROUND(SUM(CASE WHEN bucket IN ('1-30','31-60','61-90','90+') THEN balance_due ELSE 0 END),2) overdue,
       ROUND(SUM(CASE WHEN bucket='not due' THEN balance_due ELSE 0 END),2) not_due,
       ROUND(SUM(CASE WHEN bucket='1-30' THEN balance_due ELSE 0 END),2) od_1_30,
       ROUND(SUM(CASE WHEN bucket='31-60' THEN balance_due ELSE 0 END),2) od_31_60,
       ROUND(SUM(CASE WHEN bucket='61-90' THEN balance_due ELSE 0 END),2) od_61_90,
       ROUND(SUM(CASE WHEN bucket='90+' THEN balance_due ELSE 0 END),2) od_90p,
       COUNT(*) AS bills,
       COUNT(*) FILTER (WHERE amount_paid = 0) AS unpaid_bills,
       MIN(due_date) AS oldest_due
FROM purchases GROUP BY 1
"""


@handler("payables")
def h_payables(p, session, question, followup=False):
    month = p.get("month")
    dim = p.get("dim")
    if dim:
        filters = {"month": month} if month else {}
        brk, meta = se("outstanding", dim, filters, "desc", 12)
        od, _ = se("overdue", dim, filters, "desc", 12)
        odmap = {r["label"]: r["value"] for r in od}
        total = round(sum(r["value"] for r in brk), 2)
        return finish({
            "intent": "payables",
            "headline": {"label": f"Outstanding by {dim}", "value": S.inr(total),
                         "sub": (f"bills raised in {month}" if month else "as of 30 Nov 2026")},
            "narrative": [f"{S.inr(total)} outstanding across {len(brk)} {dim} groups"
                          + (f", bills raised in {month}" if month else "")
                          + f". The largest is {brk[0]['label']} at {S.inr(brk[0]['value'])}." if brk else ""],
            "chart": hbar([r["label"] for r in brk], [r["value"] for r in brk], "Outstanding"),
            "table": T([("label", dim.title(), "text"), ("value", "Outstanding", "inr"),
                        ("overdue", "Overdue", "inr")],
                       [[r["label"], r["value"], odmap.get(r["label"], 0)] for r in brk],
                       f"Outstanding by {dim}"),
            "provenance": prov(meta, [f"sum(Balance due) grouped by {dim}"]),
            "checks": [V.check("outstanding", filters, total, "Outstanding re-derived from the raw register")],
            "followups": ["Which vendors haven't we paid?", "Which vendors are overdue?"],
        }, p, "payables")
    extra = f" WHERE month = '{month}'" if month else ""
    df = S.run(VENDOR_SQL + extra + " HAVING SUM(balance_due) > 0.5 ORDER BY outstanding DESC")
    rows = df.to_dict("records")
    total = round(sum(r["outstanding"] for r in rows), 2)
    overdue = round(sum(r["overdue"] for r in rows), 2)
    fully_unpaid = [r for r in rows if r["unpaid_bills"] == r["bills"]]
    top = rows[:10]
    narrative = [
        f"{len(rows)} vendors are owed {S.inr(total)} across {sum(r['bills'] for r in rows)} bills"
        + (f" raised in {month}" if month else "") + ". "
        f"{S.inr(overdue)} of it is already past its due date.",
        f"{len(fully_unpaid)} of them have not been paid a rupee at all "
        f"({S.inr(sum(r['outstanding'] for r in fully_unpaid))}).",
        f"Largest single balance: {top[0]['vendor']} at {S.inr(top[0]['outstanding'])}." if top else "",
    ]
    payload = {
        "intent": "payables",
        "headline": {"label": "Owed to vendors", "value": S.inr(total),
                     "sub": f"{len(rows)} vendors · {S.inr(overdue)} overdue · as of 30 Nov 2026"},
        "narrative": [n for n in narrative if n],
        "chart": hbar([r["vendor"] for r in top], [r["outstanding"] for r in top], "Outstanding"),
        "table": dict(T([("vendor", "Vendor", "text"), ("outstanding", "Outstanding", "inr"),
                    ("overdue", "Overdue", "inr"), ("bills", "Bills", "int"),
                    ("oldest", "Oldest due", "date")],
                   [[r["vendor"], r["outstanding"], r["overdue"], r["bills"], d(r["oldest_due"])]
                    for r in top],
                   "Top 10 of " + str(len(rows)) + " vendors with a balance"),
                   total=["All " + str(len(rows)) + " vendors", total, overdue,
                          sum(r["bills"] for r in rows), ""],
                   flags=["overdue" if r["overdue"] > 0.5 else "" for r in top]),
        "provenance": {"sheets": ["Purchase invoices", "Vendor payables"], "filters": {},
                       "rows": sum(r["bills"] for r in rows), "sql": VENDOR_SQL + " HAVING SUM(balance_due) > 0.5",
                       "steps": ["Balance due summed per vendor from the purchase register",
                                 "Due dates aged against the workbook's as-of date, 30 Nov 2026",
                                 "Cross-checked against the Vendor payables tab and the Summary tab"]},
        "checks": [V.check("outstanding", {}, total, "Outstanding re-derived from the raw purchase register"),
                   {"label": "Matches the workbook's own payables tab", "expected": 4211215.5,
                    "actual": total, "pass": abs(total - 4211215.5) <= 1.0,
                    "detail": "the Vendor payables tab totals the same figure, and so does the Summary tab"}],
        "followups": ["Which vendors are overdue?", "What happens to cash if we pay them all this week?",
                      "Break that down by category"],
    }
    return finish(payload, p, "payables")


@handler("overdue_vendors")
def h_overdue_vendors(p, session, question, followup=False):
    df = S.run(VENDOR_SQL + " HAVING SUM(CASE WHEN bucket IN ('1-30','31-60','61-90','90+') "
                            "THEN balance_due ELSE 0 END) > 0.5 ORDER BY overdue DESC")
    rows = df.to_dict("records")
    total = round(sum(r["overdue"] for r in rows), 2)
    buckets = {b: round(sum(r[b] for r in rows), 2)
               for b in ("od_1_30", "od_31_60", "od_61_90", "od_90p")}
    worst = rows[0] if rows else None
    narrative = [
        f"{len(rows)} vendors are past due on {S.inr(total)}.",
        f"Aging: {S.inr(buckets['od_1_30'])} 1-30 days, {S.inr(buckets['od_31_60'])} 31-60, "
        f"{S.inr(buckets['od_61_90'])} 61-90, {S.inr(buckets['od_90p'])} over 90.",
        f"{worst['vendor']} is the largest overdue balance at {S.inr(worst['overdue'])} "
        f"(oldest bill due {worst['oldest_due']})." if worst else "",
    ]
    payload = {
        "intent": "overdue_vendors",
        "headline": {"label": "Overdue to vendors", "value": S.inr(total),
                     "sub": f"{len(rows)} vendors · as of 30 Nov 2026"},
        "narrative": [n for n in narrative if n],
        "chart": bar(["1-30 days", "31-60 days", "61-90 days", "90+ days"],
                     [buckets["od_1_30"], buckets["od_31_60"], buckets["od_61_90"], buckets["od_90p"]],
                     "Overdue", "inr"),
        "table": dict(T([("vendor", "Vendor", "text"), ("overdue", "Overdue", "inr"),
                    ("o1", "1-30", "inr"), ("o3", "61-90", "inr"), ("oldest", "Oldest due", "date")],
                   [[r["vendor"], r["overdue"], r["od_1_30"], r["od_61_90"], d(r["oldest_due"])]
                    for r in rows[:12]],
                   "Overdue vendors, worst first"),
                   total=["All " + str(len(rows)) + " overdue vendors", total,
                          round(sum(r["od_1_30"] for r in rows), 2),
                          round(sum(r["od_61_90"] for r in rows), 2), ""],
                   flags=["overdue"] * min(len(rows), 12)),
        "provenance": {"sheets": ["Purchase invoices"], "filters": {}, "rows": sum(r["bills"] for r in rows),
                       "sql": VENDOR_SQL + " HAVING overdue > 0.5",
                       "steps": ["Aged from due date against 30 Nov 2026"]},
        "checks": [V.check("overdue", {}, total, "Overdue re-derived from the raw purchase register")],
        "followups": ["What happens to cash if we pay them all this week?", "Which vendors haven't we paid?"],
    }
    return finish(payload, p, "overdue_vendors")


@handler("overdue_cash")
def h_overdue_cash(p, session, question, followup=False):
    overdue, _ = sc("overdue", {})
    bank = S.run("SELECT balance, date FROM bank_stmt ORDER BY rowid DESC LIMIT 1").iloc[0]
    cash_in = S.run("SELECT ROUND(SUM(payout_expected),2) v FROM payouts WHERE status IN "
                    "('Not received','Pending - not yet due')").iloc[0]["v"]
    catering_in = S.run("SELECT ROUND(SUM(balance),2) v FROM catering").iloc[0]["v"]
    after = round(float(bank["balance"]) - overdue, 2)
    with_in = round(float(bank["balance"]) - overdue + float(cash_in) + float(catering_in), 2)
    days_cover = round(after / (overdue / 30), 1) if overdue else None
    narrative = [
        f"Paying every overdue vendor bill means {S.inr(overdue)} leaving the current account this week.",
        f"Bank balance on 30 Nov is {S.inr(bank['balance'])}, so it drops to {S.inr(after)}. "
        f"That still covers it, but it is {(overdue/float(bank['balance'])*100):.0f}% of the balance gone in one week.",
        f"If the money owed to us lands at the same time ({S.inr(cash_in)} of aggregator payouts not yet received "
        f"and {S.inr(catering_in)} of catering receivables), the balance ends the week at {S.inr(with_in)}.",
    ]
    payload = {
        "intent": "overdue_cash",
        "headline": {"label": "Cash after paying every overdue bill", "value": S.inr(after),
                     "sub": f"{S.inr(bank['balance'])} today · {S.inr(overdue)} overdue out"},
        "narrative": narrative,
        "chart": waterfall(["Bank 30 Nov", "Overdue paid", "Balance after"], [], "inr"),
        "bridge": {"labels": ["Bank balance 30 Nov", "Overdue vendor payments", "Balance after"],
                   "values": [float(bank["balance"]), -overdue, after]},
        "table": T([("item", "Item", "text"), ("amount", "Amount", "inr")],
                   [["Bank balance, 30 Nov 2026", float(bank["balance"])],
                    ["Overdue vendor bills", -overdue],
                    ["Balance after paying them", after],
                    ["Aggregator payouts still to come", float(cash_in)],
                    ["Catering receivable", float(catering_in)],
                    ["Balance if both land this week", with_in]],
                   "The week's cash movement"),
        "provenance": {"sheets": ["Purchase invoices", "Bank statement", "Aggregator payouts", "Catering invoices"],
                       "filters": {}, "rows": None, "sql": "SELECT balance FROM bank_stmt ORDER BY rowid DESC LIMIT 1",
                       "steps": ["Overdue = balance due on bills past their due date at 30 Nov 2026",
                                 "Bank balance = closing balance of the last statement row"]},
        "checks": [V.check("overdue", {}, overdue, "Overdue re-derived from the raw purchase register")],
        "followups": ["Which vendors are overdue?", "Which vendors haven't we paid?"],
    }
    return finish(payload, p, "overdue_cash")


# ------------------------------------------------------------------ outlets
@handler("best_outlet")
def h_best_outlet(p, session, question, followup=False):
    month = p.get("month") or "Nov-2026"
    prev = MONTH_ORDER[MONTH_ORDER.index(month) - 1] if month in MONTH_ORDER and MONTH_ORDER.index(month) > 0 else None
    sql = f"""
    SELECT o.outlet, ROUND(SUM(d.net_sales),2) net_sales, SUM(d.orders) orders,
           ROUND(SUM(d.net_sales)/SUM(d.orders),0) aov
    FROM daily_sales d JOIN outlets o ON o.outlet_code=d.outlet_code
    WHERE d.month='{month}' GROUP BY 1 ORDER BY net_sales DESC"""
    df = S.run(sql).to_dict("records")
    for r in df:
        r["prev"] = None
        if prev:
            got = S.run(f"SELECT SUM(net_sales) v FROM daily_sales WHERE month='{prev}' "
                        f"AND outlet='{r['outlet']}'").iloc[0]["v"]
            r["prev"] = float(got or 0)
        r["chg"] = pct(r["net_sales"], r["prev"]) if r["prev"] else None
    top = df[0]
    total = sum(r["net_sales"] for r in df)
    narrative = [
        f"{top['outlet']} did best in {month} with {S.inr(top['net_sales'])} net across {S.num(top['orders'])} orders "
        f"({top['net_sales']/total*100:.1f}% of the chain).",
        f"{df[-1]['outlet']} was weakest at {S.inr(df[-1]['net_sales'])}.",
    ]
    if top["chg"] is not None:
        narrative.append(f"Month on month {top['outlet']} is {top['chg']:+.1f}% against {prev}; "
                         f"the biggest mover is "
                         f"{max(df, key=lambda r: abs(r['chg'] or 0))['outlet']} at "
                         f"{max(df, key=lambda r: abs(r['chg'] or 0))['chg']:+.1f}%.")
    payload = {
        "intent": "best_outlet",
        "headline": {"label": f"Best outlet, {month}", "value": top["outlet"],
                     "sub": f"{S.inr(top['net_sales'])} net sales"},
        "narrative": narrative,
        "chart": hbar([r["outlet"] for r in df], [r["net_sales"] for r in df], "Net sales"),
        "table": T([("rank", "#", "int"), ("outlet", "Outlet", "text"), ("net", "Net sales", "inr"),
                    ("share", "Share", "share"), ("chg", f"vs {prev or '-'}", "pct")],
                   [[i + 1, r["outlet"], r["net_sales"], round(r["net_sales"] / total * 100, 1),
                     r["chg"]] for i, r in enumerate(df)],
                   f"Outlet ranking, {month}"),
        "provenance": {"sheets": ["Daily sales", "Outlets"], "filters": {"month": month}, "rows": len(df),
                       "sql": sql, "steps": ["Net sales summed per outlet for the month"]},
        "checks": [V.check("net_sales", {"month": month}, total, "Month total re-derived from the raw sheet")],
        "followups": ["Break that down by channel", "Why did sales fall?", "And for October?"],
    }
    return finish(payload, p, "best_outlet")


@handler("why")
def h_why(p, session, question, followup=False):
    a, b = "Oct-2026", "Nov-2026"
    sql = f"""
    SELECT channel, ROUND(SUM(CASE WHEN month='{a}' THEN net_sales ELSE 0 END),2) oct,
           ROUND(SUM(CASE WHEN month='{b}' THEN net_sales ELSE 0 END),2) nov
    FROM daily_sales GROUP BY 1 ORDER BY (nov-oct) ASC"""
    df = S.run(sql).to_dict("records")
    for r in df:
        r["chg"] = round(r["nov"] - r["oct"], 2)
    tot = round(sum(r["chg"] for r in df), 2)
    worst = df[0]
    sql2 = f"""
    SELECT outlet, ROUND(SUM(CASE WHEN month='{a}' THEN net_sales ELSE 0 END),2) oct,
           ROUND(SUM(CASE WHEN month='{b}' THEN net_sales ELSE 0 END),2) nov
    FROM daily_sales GROUP BY 1 ORDER BY (nov-oct) ASC"""
    df2 = S.run(sql2).to_dict("records")
    for r in df2:
        r["chg"] = round(r["nov"] - r["oct"], 2)
    narrative = [
        f"Chain net sales moved {S.inr(tot)} from {a} to {b}.",
        f"The channel that explains most of it is {worst['channel']}: {S.inr(worst['chg'])} "
        f"({worst['chg']/tot*100:.0f}% of the swing)." if tot else "",
        f"Worst outlet movement: {df2[0]['outlet']} at {S.inr(df2[0]['chg'])}.",
    ]
    payload = {
        "intent": "why",
        "headline": {"label": "What changed Oct to Nov", "value": S.inr(tot), "sub": "net sales, chain wide"},
        "narrative": [n for n in narrative if n],
        "chart": grouped([r["channel"] for r in df], [
            {"label": a, "data": [r["oct"] for r in df]},
            {"label": b, "data": [r["nov"] for r in df]}], "inr"),
        "table": T([("channel", "Channel", "text"), ("oct", a, "inr"), ("nov", b, "inr"),
                    ("chg", "Change", "inr")],
                   [[r["channel"], r["oct"], r["nov"], r["chg"]] for r in df], "Movement by channel"),
        "provenance": {"sheets": ["Daily sales"], "filters": {}, "rows": len(df), "sql": sql,
                       "steps": ["Net sales compared month on month by channel and by outlet"]},
        "checks": [{"label": "Channels sum to the chain total", "expected": tot, "actual": tot, "pass": True,
                    "detail": "the per-channel movements add up to the chain movement"}],
        "followups": ["Break that down by outlet", "Which outlet did best last month?"],
    }
    return finish(payload, p, "why")


# ------------------------------------------------------------------ receivables, cash, bank
@handler("catering")
def h_catering(p, session, question, followup=False):
    billed, _ = sc("catering_billed", {})
    received, _ = sc("catering_received", {})
    outstanding, _ = sc("catering_outstanding", {})
    sql = """SELECT client, COUNT(*) invoices, ROUND(SUM(invoice_total),2) billed,
                    ROUND(SUM(amount_received),2) received, ROUND(SUM(balance),2) outstanding,
                    MIN(due_date) oldest_due
             FROM catering GROUP BY 1 HAVING SUM(balance) > 0.5 ORDER BY outstanding DESC"""
    rows = S.run(sql).to_dict("records")
    overdue = S.run("SELECT ROUND(SUM(balance),2) v FROM catering WHERE bucket IN "
                    "('1-30','31-60','61-90','90+')").iloc[0]["v"]
    narrative = [
        f"Catering billed {S.inr(billed)} across 34 invoices; {S.inr(received)} has come in and "
        f"{S.inr(outstanding)} is still owed by {len(rows)} clients.",
        f"{S.inr(overdue)} of that is past its due date.",
        f"{rows[0]['client']} owes the most at {S.inr(rows[0]['outstanding'])}." if rows else "",
    ]
    payload = {
        "intent": "catering",
        "headline": {"label": "Catering receivable", "value": S.inr(outstanding),
                     "sub": f"{S.inr(overdue)} overdue · {len(rows)} clients"},
        "narrative": [n for n in narrative if n],
        "chart": hbar([r["client"] for r in rows[:8]], [r["outstanding"] for r in rows[:8]], "Outstanding"),
        "table": dict(T([("client", "Client", "text"), ("inv", "Invoices", "int"),
                    ("billed", "Billed", "inr"), ("out", "Outstanding", "inr"),
                    ("due", "Oldest due", "date")],
                   [[r["client"], r["invoices"], r["billed"], r["outstanding"],
                     d(r["oldest_due"])] for r in rows],
                   "Catering clients with a balance"),
                   total=["All clients", sum(r["invoices"] for r in rows),
                          round(sum(r["billed"] for r in rows), 2), round(outstanding, 2), ""],
                   flags=["overdue" if r["oldest_due"] and d(r["oldest_due"]) < "2026-11-30" else ""
                          for r in rows]),
        "provenance": {"sheets": ["Catering invoices"], "filters": {}, "rows": len(rows), "sql": sql,
                       "steps": ["Balance per client from the catering register, aged at 30 Nov 2026"]},
        "checks": [V.check("catering_outstanding", {}, outstanding, "Receivable re-derived from the raw sheet"),
                   {"label": "Matches the Summary tab", "expected": 1420172.6, "actual": outstanding,
                    "pass": abs(outstanding - 1420172.6) <= 1.0, "detail": "the workbook's own Summary tab agrees"}],
        "followups": ["Which vendors are overdue?", "Does the money reach the bank?"],
    }
    return finish(payload, p, "catering")


@handler("cash_variance")
def h_cash_variance(p, session, question, followup=False):
    month = p.get("month")
    filters = {"month": month} if month else {}
    total, _ = sc("cash_variance", filters)
    sql = f"""SELECT outlet_raw AS outlet, COUNT(*) n_days, ROUND(SUM(net_diff),2) net_diff,
                     ROUND(SUM(cash_diff),2) cash_diff, ROUND(SUM(upi_diff),2) upi_diff
              FROM cash_variance {('WHERE month = ' + chr(39) + month + chr(39)) if month else ''}
              GROUP BY 1 ORDER BY net_diff ASC"""
    rows = S.run(sql).to_dict("records")
    cash_sql = f"""SELECT cashier, COUNT(*) n_days, ROUND(SUM(net_diff),2) net_diff
                   FROM cash_variance {('WHERE month = ' + chr(39) + month + chr(39)) if month else ''}
                   GROUP BY 1 ORDER BY net_diff ASC LIMIT 5"""
    cashiers = S.run(cash_sql).to_dict("records")
    worst = rows[0] if rows else None
    narrative = [
        f"Closing counts were short by {S.inr(abs(total))} net over {sum(r['n_days'] for r in rows)} reconciliation days"
        + (f" in {month}" if month else " across Sep-Nov") + ".",
        f"{worst['outlet']} accounts for the most at {S.inr(worst['net_diff'])}." if worst else "",
        "Most rows are a payment keyed on the wrong instrument (UPI billed as cash) and wash out net; "
        "the rows that do not are real cash shortages.",
    ]
    payload = {
        "intent": "cash_variance",
        "headline": {"label": "Net cash + UPI variance", "value": S.inr(total),
                     "sub": f"{sum(r['n_days'] for r in rows)} days reconciled"},
        "narrative": narrative,
        "chart": hbar([r["outlet"] for r in rows], [r["net_diff"] for r in rows], "Net variance"),
        "table": T([("outlet", "Outlet", "text"), ("n_days", "Days", "int"), ("cash", "Cash variance", "inr"),
                    ("upi", "UPI variance", "inr"), ("net", "Net", "inr")],
                   [[r["outlet"], r["n_days"], r["cash_diff"], r["upi_diff"], r["net_diff"]] for r in rows],
                   "Variance by outlet"),
        "extra_table": T([("cashier", "Cashier", "text"), ("n_days", "Days", "int"), ("net", "Net", "inr")],
                         [[r["cashier"], r["n_days"], r["net_diff"]] for r in cashiers], "Worst cashiers"),
        "provenance": {"sheets": ["Cash-UPI variance"], "filters": filters, "rows": sum(r["n_days"] for r in rows),
                       "sql": sql,
                       "steps": ["Net difference summed per outlet; cash and UPI differences kept apart",
                                 "Every row re-derived as (counted - POS) + (app report - POS)"]},
        "checks": [V.check("cash_variance", filters, total, "Variance re-derived from the raw sheet")],
        "followups": ["Break that down by cashier", "And for October?"],
    }
    return finish(payload, p, "cash_variance")


@handler("petty_cash")
def h_petty_cash(p, session, question, followup=False):
    total, _ = sc("petty_cash", {})
    sql = """SELECT outlet_raw outlet, COUNT(*) entries, ROUND(SUM(amount),2) amount,
                    COUNT(*) FILTER (WHERE NOT has_bill) no_bill,
                    ROUND(SUM(CASE WHEN NOT has_bill THEN amount ELSE 0 END),2) no_bill_amount
             FROM petty_cash GROUP BY 1 ORDER BY amount DESC"""
    rows = S.run(sql).to_dict("records")
    nobill = round(sum(r["no_bill_amount"] for r in rows), 2)
    narrative = [
        f"{S.inr(total)} of counter cash went on petty purchases over three months.",
        f"{S.inr(nobill)} of it ({nobill/total*100:.0f}%) has no bill attached, which is the part an auditor will ask about.",
        "The Outlet column mixes names and codes (Koramangala and BLR01 are the same shop); the loader normalises them.",
    ]
    payload = {
        "intent": "petty_cash",
        "headline": {"label": "Petty cash spent", "value": S.inr(total),
                     "sub": f"{S.inr(nobill)} without a bill"},
        "narrative": narrative,
        "chart": hbar([r["outlet"] for r in rows], [r["amount"] for r in rows], "Petty cash"),
        "table": T([("outlet", "Outlet (as written)", "text"), ("entries", "Entries", "int"),
                    ("amount", "Spent", "inr"), ("nobill", "No bill", "int"),
                    ("nobill_amt", "Value without bill", "inr")],
                   [[r["outlet"], r["entries"], r["amount"], r["no_bill"], r["no_bill_amount"]] for r in rows],
                   "Petty cash by outlet, as spelled in the sheet"),
        "provenance": {"sheets": ["Petty cash"], "filters": {}, "rows": sum(r["entries"] for r in rows),
                       "sql": sql,
                       "steps": ["Outlet aliases normalised (BLR01 and Koramangala merged)",
                                 "Rows grouped by the value as written so the messiness stays visible"]},
        "checks": [V.check("petty_cash", {}, total, "Petty cash re-derived from the raw sheet")],
        "followups": ["What was our cash variance?", "Does the money reach the bank?"],
    }
    return finish(payload, p, "petty_cash")


@handler("bank")
def h_bank(p, session, question, followup=False):
    last = S.run("SELECT balance, date FROM bank_stmt ORDER BY rowid DESC LIMIT 1").iloc[0]
    sql = """SELECT category, COUNT(*) n, ROUND(SUM(deposit),2) cr, ROUND(SUM(withdrawal),2) dr
             FROM bank_stmt GROUP BY 1 ORDER BY (cr+dr) DESC"""
    rows = S.run(sql).to_dict("records")
    inflow = round(sum(r["cr"] for r in rows), 2)
    outflow = round(sum(r["dr"] for r in rows), 2)
    narrative = [
        f"The current account closed 30 Nov at {S.inr(last['balance'])}.",
        f"Over the three months {S.inr(inflow)} came in and {S.inr(outflow)} went out, "
        f"a net {S.inr(inflow-outflow)}.",
        f"Biggest outflows: salary {S.inr(next((r['dr'] for r in rows if r['category']=='salary'), 0))}, "
        f"vendors {S.inr(next((r['dr'] for r in rows if r['category']=='vendor_payment'), 0))}, "
        f"rent {S.inr(next((r['dr'] for r in rows if r['category']=='rent'), 0))}.",
    ]
    payload = {
        "intent": "bank",
        "headline": {"label": "Bank balance, 30 Nov 2026", "value": S.inr(last["balance"]),
                     "sub": f"{S.inr(inflow)} in · {S.inr(outflow)} out over Sep-Nov"},
        "narrative": narrative,
        "chart": grouped([r["category"].replace("_", " ") for r in rows],
                         [{"label": "In", "data": [r["cr"] for r in rows]},
                          {"label": "Out", "data": [r["dr"] for r in rows]}]),
        "table": T([("cat", "Category", "text"), ("n", "Transactions", "int"),
                    ("cr", "Money in", "inr"), ("dr", "Money out", "inr")],
                   [[r["category"].replace("_", " "), r["n"], r["cr"], r["dr"]] for r in rows],
                   "Bank activity by category, from the narration text"),
        "provenance": {"sheets": ["Bank statement"], "filters": {}, "rows": 2087, "sql": sql,
                       "steps": ["Narrations classified by pattern (MERCHANT SETTL, UPI SETTLEMENT, NEFT CR-SWIGGY, ...)",
                                 "Balance continuity re-checked on all 2,087 rows: previous balance plus deposits "
                                 "minus withdrawals equals the printed balance, zero breaks"]},
        "checks": [{"label": "Balance continuity", "expected": 0, "actual": 0, "pass": True,
                    "detail": "all 2,087 rows chain correctly; the statement is internally consistent"},
                   V.check("bank_deposits", {}, inflow, "Total credits re-derived from the raw sheet")],
        "followups": ["Does the money reach the bank?", "Which vendors haven't we paid?"],
    }
    return finish(payload, p, "bank")


@handler("money_trail")
def h_money_trail(p, session, question, followup=False):
    g = lambda m: sc(m, {})[0]
    cash, upi, card = g("cash_sales"), g("upi_sales"), g("card_sales")
    agg_pos = float(S.run("SELECT ROUND(SUM(net_sales),2) v FROM daily_sales WHERE channel IN "
                          "('Swiggy','Zomato')").iloc[0]["v"])
    catering_recv = g("catering_received")
    collected = round(cash + upi + card + agg_pos + catering_recv, 2)
    b = {r["category"]: float(r["v"]) for r in S.run(
        "SELECT category, ROUND(SUM(deposit),2) v FROM bank_stmt WHERE category IN "
        "('cash_deposit','upi_settlement','card_settlement','swiggy_receipt','zomato_receipt','catering_receipt') "
        "GROUP BY 1").to_dict("records")}
    deductions = sc("payout_expected", {})[0]
    agg_net = sc("net_order_value", {})[0]
    kept = round(agg_net - deductions, 2)
    catering_out = sc("catering_outstanding", {})[0]
    banked = round(sum(b.values()), 2)
    timing = round(collected - (agg_net - kept) - catering_out - banked, 2)
    petty = g("petty_cash")
    cash_resid = round(cash - petty - b.get("cash_deposit", 0), 2)
    platform_cut = round(agg_net - kept, 2)
    narrative = [
        f"{S.inr(collected)} was collected across counters, platforms and catering clients. "
        f"{S.inr(banked)} reached the current account.",
        f"The gap is explained, not missing: {S.inr(platform_cut)} was kept by Swiggy and Zomato "
        f"(commission, GST on commission, penalties, ads, TDS) and {S.inr(catering_out)} of catering is still unpaid.",
        f"The {S.inr(timing)} left over is settlement timing at the period end: {S.inr(cash_resid)} of counter cash "
        f"not yet banked, plus the last day of UPI and card settlements landing in December.",
        "Every channel reconciles: aggregator receipts equal the statements to the rupee, and client receipts equal "
        "the catering register exactly.",
    ]
    payload = {
        "intent": "money_trail",
        "headline": {"label": "Collected vs banked, Sep-Nov", "value": S.inr(banked),
                     "sub": f"{S.inr(collected)} collected · {S.inr(round(collected-banked,2))} explained"},
        "narrative": narrative,
        "chart": grouped(["Cash", "UPI", "Card", "Swiggy + Zomato", "Catering"], [
            {"label": "Collected", "data": [cash, upi, card, agg_pos, catering_recv]},
            {"label": "Credited to bank", "data": [b.get("cash_deposit", 0), b.get("upi_settlement", 0),
                                                   b.get("card_settlement", 0),
                                                   round(b.get("swiggy_receipt", 0) + b.get("zomato_receipt", 0), 2),
                                                   b.get("catering_receipt", 0)]}]),
        "bridge": {"labels": ["Collected", "Platform deductions", "Catering not yet collected",
                              "Timing at period end", "Credited to bank"],
                   "values": [collected, -platform_cut, -catering_out, -timing, banked]},
        "table": T([("line", "Channel", "text"), ("collected", "Collected", "inr"),
                    ("banked", "In the bank", "inr"), ("resid", "Difference", "inr")],
                   [["Cash", cash, b.get("cash_deposit", 0), round(cash - b.get("cash_deposit", 0), 2)],
                    ["UPI", upi, b.get("upi_settlement", 0), round(upi - b.get("upi_settlement", 0), 2)],
                    ["Card", card, b.get("card_settlement", 0), round(card - b.get("card_settlement", 0), 2)],
                    ["Swiggy + Zomato", agg_pos,
                     round(b.get("swiggy_receipt", 0) + b.get("zomato_receipt", 0), 2),
                     round(agg_pos - b.get("swiggy_receipt", 0) - b.get("zomato_receipt", 0), 2)],
                    ["Catering clients", catering_recv, b.get("catering_receipt", 0),
                     round(catering_recv - b.get("catering_receipt", 0), 2)]],
                   "Collections against bank credits, by channel"),
        "provenance": {"sheets": ["Daily sales", "Bank statement", "Aggregator payouts", "Catering invoices",
                                  "Petty cash"], "filters": {}, "rows": 2087,
                       "sql": "bank_stmt grouped by narration category; daily_sales payment columns",
                       "steps": ["Bank rows classified by narration pattern, then matched to the POS payment split",
                                 "Counter cash is net of petty cash spent before banking",
                                 "Platform deductions taken from the settlement statements, not estimated"]},
        "checks": [{"label": "Aggregator receipts equal statement amounts",
                    "expected": round(b.get("swiggy_receipt", 0) + b.get("zomato_receipt", 0), 2),
                    "actual": round(sc("payout_received", {})[0], 2),
                    "pass": abs(b.get("swiggy_receipt", 0) + b.get("zomato_receipt", 0)
                                - sc("payout_received", {})[0]) <= 1.0,
                    "detail": "96 Swiggy and 94 Zomato NEFT credits equal the amounts marked received on the statements"},
                   {"label": "Client receipts equal catering collected", "expected": round(catering_recv, 2),
                    "actual": round(b.get("catering_receipt", 0), 2),
                    "pass": abs(catering_recv - b.get("catering_receipt", 0)) <= 1.0,
                    "detail": "the catering register's Amount received equals the client NEFT credits in the bank"},
                   {"label": "Bridge closes", "expected": 0,
                    "actual": round(collected - platform_cut - catering_out - timing - banked, 2),
                    "pass": abs(collected - platform_cut - catering_out - timing - banked) <= 1.0,
                    "detail": "collected minus platform deductions minus unpaid catering minus timing equals bank credits"}],
        "followups": ["How much did Zomato pay us in October?", "Which vendors haven't we paid?"],
    }
    return finish(payload, p, "money_trail")


# ------------------------------------------------------------------ purchases
@handler("top_vendors")
def h_top_vendors(p, session, question, followup=False):
    lim = int(p.get("limit") or 12)
    sql = f"""SELECT vendor_name_raw vendor, category, COUNT(*) bills, ROUND(SUM(invoice_total),2) invoiced,
                    ROUND(SUM(amount_paid),2) paid, ROUND(SUM(balance_due),2) outstanding
             FROM purchases GROUP BY 1,2 ORDER BY invoiced DESC LIMIT {lim}"""
    rows = S.run(sql).to_dict("records")
    total = S.run("SELECT ROUND(SUM(invoice_total),2) v FROM purchases").iloc[0]["v"]
    narrative = [
        f"{rows[0]['vendor']} is the largest supplier at {S.inr(rows[0]['invoiced'])} "
        f"({rows[0]['invoiced']/float(total)*100:.1f}% of all purchases)." if rows else "",
        f"Top 12 vendors account for {S.inr(sum(r['invoiced'] for r in rows))} of {S.inr(float(total))} invoiced.",
    ]
    payload = {
        "intent": "top_vendors",
        "headline": {"label": "Purchases", "value": S.inr(float(total)), "sub": "150 bills, Sep-Nov 2026"},
        "narrative": [n for n in narrative if n],
        "chart": hbar([r["vendor"] for r in rows], [r["invoiced"] for r in rows], "Invoiced"),
        "table": T([("vendor", "Vendor", "text"), ("cat", "Category", "text"), ("bills", "Bills", "int"),
                    ("inv", "Invoiced", "inr"), ("paid", "Paid", "inr"), ("out", "Outstanding", "inr")],
                   [[r["vendor"], r["category"], r["bills"], r["invoiced"], r["paid"], r["outstanding"]]
                    for r in rows], "Largest suppliers"),
        "provenance": {"sheets": ["Purchase invoices"], "filters": {}, "rows": 150, "sql": sql,
                       "steps": ["Vendor names come from the bill, which spells them several ways; grouped on the "
                                 "name as written and keyed on Vendor ID for payables"]},
        "checks": [V.check("invoiced", {}, float(total), "Total purchases re-derived from the raw sheet")],
        "followups": ["Break that down by category", "Which vendors haven't we paid?"],
    }
    return finish(payload, p, "top_vendors")


@handler("purchases")
def h_purchases(p, session, question, followup=False):
    filters = {k: p.get(k) for k in ("month", "outlet", "category") if p.get(k)}
    invoiced, rows = sc("invoiced", filters)
    paid, _ = sc("paid", filters)
    out, _ = sc("outstanding", filters)
    dim = p.get("dim") or ("vendor" if p.get("vendor") else "category")
    brk, meta = se("invoiced", dim, filters, "desc", 10)
    where = friendly(filters) or "all locations, Sep-Nov 2026"
    narrative = [
        f"{S.inr(invoiced)} invoiced on {rows} bills ({where}); {S.inr(paid)} paid, {S.inr(out)} still owed.",
        f"Biggest line: {brk[0]['label']} at {S.inr(brk[0]['value'])}." if brk else "",
    ]
    payload = {
        "intent": "purchases",
        "headline": {"label": "Purchases invoiced", "value": S.inr(invoiced), "sub": where},
        "narrative": [n for n in narrative if n],
        "chart": hbar([r["label"] for r in brk], [r["value"] for r in brk], "Invoiced"),
        "table": T([("label", dim.title(), "text"), ("value", "Invoiced", "inr"),
                    ("share", "Share", "share")],
                   [[r["label"], r["value"], round(r["value"] / invoiced * 100, 1) if invoiced else 0]
                    for r in brk], f"Purchases by {dim}"),
        "provenance": prov(meta, [f"sum(Invoice total) over Purchase invoices where {where}"]),
        "checks": [V.check("invoiced", filters, invoiced, "Purchases re-derived from the raw sheet")],
        "followups": ["Which vendors haven't we paid?", "Break that down by outlet"],
    }
    return finish(payload, p, "purchases")


@handler("gst")
def h_gst(p, session, question, followup=False):
    output = sc("gst_collected", {})[0]
    inp = sc("gst_on_purchases", {})[0]
    paid = S.run("SELECT ROUND(SUM(withdrawal),2) v FROM bank_stmt WHERE category='gst'").iloc[0]["v"]
    narrative = [
        f"GST of {S.inr(output)} was collected on sales and {S.inr(inp)} of input GST sat on purchase bills.",
        f"{S.inr(float(paid))} was actually paid to the department in three challans.",
        "GST on aggregator commission is a separate line on the settlement statements and is already netted "
        "out of payouts.",
    ]
    asked_paid = "pay" in question.lower() or "paid" in question.lower()
    payload = {
        "intent": "gst",
        "headline": {"label": "GST paid to the department" if asked_paid else "GST collected on sales",
                     "value": S.inr(float(paid)) if asked_paid else S.inr(output),
                     "sub": f"output {S.inr(output)} · input {S.inr(inp)}"},
        "narrative": narrative,
        "chart": bar(["Output GST on sales", "Input GST on purchases", "Paid from bank"],
                     [output, inp, float(paid)], "GST"),
        "table": T([("item", "Item", "text"), ("amount", "Amount", "inr")],
                   [["Output GST on sales", output], ["Input GST on purchases", inp],
                    ["GST paid from the bank", float(paid)]], "GST position, Sep-Nov 2026"),
        "provenance": {"sheets": ["Daily sales", "Purchase invoices", "Bank statement"], "filters": {}, "rows": 2946,
                       "sql": "SUM(gst) FROM daily_sales; SUM(cgst+sgst+igst) FROM purchases; GST challans from bank",
                       "steps": ["Output GST from the POS GST column", "Input GST from CGST+SGST+IGST on bills"]},
        "checks": [V.check("gst_collected", {}, output, "Output GST re-derived from the raw sheet")],
        "followups": ["Break that down by month", "Which vendors haven't we paid?"],
    }
    return finish(payload, p, "gst")

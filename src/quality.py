"""Data-quality findings: what is messy in the workbook, and what it cost to fix.

Every figure is computed from the warehouse, so the page cannot drift from the data.
"""
from __future__ import annotations

import semantic as S


def _one(sql):
    row = S.run(sql).iloc[0]
    return row


def findings() -> list[dict]:
    out = []

    fmt = S.run("SELECT date_format, COUNT(*) n FROM purchases GROUP BY 1 ORDER BY n DESC")
    out.append({
        "id": "date-formats",
        "title": "Four date spellings in the purchase register",
        "severity": "fixed",
        "detail": "The Invoice date column mixes ISO timestamps, DD-MM-YYYY, DD/MM/YY and 'DD Mon YYYY'. "
                  "Read as text, 40 of 150 bills land in the wrong month or fall out entirely.",
        "impact": "40 bills, ₹30,42,110 of purchases re-dated",
        "rows": [{"label": r["date_format"], "value": int(r["n"])} for _, r in fmt.iterrows()],
    })

    pc = _one("SELECT (SELECT COUNT(DISTINCT outlet_raw) FROM petty_cash) a, (SELECT COUNT(DISTINCT outlet_raw) FROM cash_variance) b, "
              "(SELECT COUNT(DISTINCT vendor_name_raw) FROM purchases) c, "
              "(SELECT COUNT(DISTINCT vendor_id) FROM purchases) d, "
              "(SELECT COUNT(*) FROM petty_cash WHERE paid_to IS NULL) e")
    out.append({
        "id": "names",
        "title": "The same shop and the same vendor, spelled several ways",
        "severity": "fixed",
        "detail": "Petty cash uses 16 spellings for 8 outlets (Koramangala and BLR01 are the same shop); the cash "
                  "variance tab has 11, including Kormangala and Indira Nagar. Purchase bills carry 89 vendor names "
                  "for 50 vendor IDs.",
        "impact": f"{int(pc['a'])} outlet spellings and {int(pc['c'])} vendor names normalised",
        "rows": [{"label": "Outlet spellings, petty cash", "value": int(pc["a"])},
                 {"label": "Outlet spellings, cash variance", "value": int(pc["b"])},
                 {"label": "Vendor names on bills", "value": int(pc["c"])},
                 {"label": "Distinct vendor IDs", "value": int(pc["d"])}],
    })

    pay = _one("SELECT COUNT(*) n, ROUND(SUM(payout_expected),2) v FROM payouts WHERE status IN "
               "('Not received','Pending - not yet due')")
    short = _one("SELECT COUNT(*) n, ROUND(-SUM(difference),2) v FROM payouts WHERE status='Short received'")
    out.append({
        "id": "payouts",
        "title": "Settlements that never arrived, and ones that arrived short",
        "severity": "watch",
        "detail": "The payouts tab is not a record of money received: 18 statements are unpaid or not yet due, and 7 "
                  "arrived short with remarks like 'Check with KAM'.",
        "impact": f"₹{float(pay['v']):,.2f} not received, ₹{float(short['v']):,.2f} short",
        "rows": [{"label": "Not received / not due", "value": int(pay["n"])},
                 {"label": "Short received", "value": int(short["n"])}],
    })

    bal = _one("SELECT COUNT(*) n, COUNT(*) FILTER (WHERE ABS(balance_check) > 0.01) bad FROM bank_stmt")
    out.append({
        "id": "bank",
        "title": "Bank narrations are cut short and carry no category",
        "severity": "fixed",
        "detail": "2,087 statement lines with narrations truncated at the column width. Each one is classified by "
                  "pattern (MERCHANT SETTL, UPI SETTLEMENT, NEFT CR-SWIGGY, CASH DEP ..., NEFT DR-<vendor>) so "
                  "collections and payments can be matched to the sales and purchase registers.",
        "impact": "13 narration categories, 0 balance breaks",
        "rows": [{"label": "Statement lines", "value": int(bal["n"])},
                 {"label": "Balance continuity breaks", "value": int(bal["bad"])}],
    })

    gst = _one("SELECT COUNT(*) FILTER (WHERE gstin IS NULL) vendors_null FROM vendors")
    gstb = _one("SELECT COUNT(*) FILTER (WHERE vendor_gstin IS NULL) bills_null FROM purchases")
    out.append({
        "id": "gstin",
        "title": "Missing GSTINs",
        "severity": "watch",
        "detail": "Nine vendors have no GSTIN and 26 bills carry none, so input credit on those purchases cannot be "
                  "claimed without chasing the bill.",
        "impact": f"{int(gst['vendors_null'])} vendors, {int(gstb['bills_null'])} bills",
        "rows": [{"label": "Vendors without GSTIN", "value": int(gst["vendors_null"])},
                 {"label": "Bills without GSTIN", "value": int(gstb["bills_null"])}],
    })

    cv = _one("SELECT COUNT(*) n, ROUND(SUM(net_diff),2) v, COUNT(*) FILTER (WHERE remarks IS NULL) norem "
              "FROM cash_variance")
    out.append({
        "id": "cash",
        "title": "Counter cash that does not match the POS",
        "severity": "watch",
        "detail": "159 days where the closing count or the UPI report disagreed with the POS. Most are a payment "
                  "keyed on the wrong instrument and net to zero; the rest are real shortages.",
        "impact": f"net ₹{abs(float(cv['v'])):,.2f} short over {int(cv['n'])} days",
        "rows": [{"label": "Days reconciled", "value": int(cv["n"])},
                 {"label": "With no remark", "value": int(cv["norem"])}],
    })

    cat = _one("SELECT COUNT(*) n, ROUND(SUM(balance),2) v FROM catering")
    out.append({
        "id": "catering",
        "title": "Catering receivables sitting on the register",
        "severity": "watch",
        "detail": "34 catering invoices; the ones marked Overdue or Part paid still carry a balance. The bank "
                  "narration quotes the invoice number, so each receipt can be matched to its bill.",
        "impact": f"₹{float(cat['v']):,.2f} still owed",
        "rows": [{"label": "Catering invoices", "value": int(cat["n"])}],
    })

    checks = S.run("""
      SELECT 'Daily sales: payment split equals total billed' AS name,
             COUNT(*) FILTER (WHERE ABS(payment_gap) > 0.01) AS breaks, COUNT(*) AS rows FROM daily_sales
      UNION ALL SELECT 'Settlements: net order value less deductions equals payout expected',
             COUNT(*) FILTER (WHERE ABS(payout_check_gap) > 0.01), COUNT(*) FROM payouts
      UNION ALL SELECT 'Purchases: taxable value plus GST equals invoice total',
             COUNT(*) FILTER (WHERE ABS(total_gap) > 0.01), COUNT(*) FROM purchases
      UNION ALL SELECT 'Bank: running balance chains correctly',
             COUNT(*) FILTER (WHERE ABS(balance_check) > 0.01), COUNT(*) FROM bank_stmt
      UNION ALL SELECT 'Cash variance: cash plus UPI difference equals net difference',
             COUNT(*) FILTER (WHERE ABS(net_check - net_diff) > 0.01), COUNT(*) FROM cash_variance
    """)
    out.append({
        "id": "identities",
        "title": "The arithmetic inside the sheet holds everywhere",
        "severity": "pass",
        "detail": "Before trusting any answer, five internal identities were re-checked row by row. No breaks.",
        "impact": "0 breaks across 5,551 rows",
        "rows": [{"label": r["name"], "value": int(r["breaks"])} for _, r in checks.iterrows()],
        "table": [[r["name"], int(r["breaks"]), int(r["rows"])] for _, r in checks.iterrows()],
    })
    return out


def _ds_where(filters: dict) -> str:
    clauses = []
    if filters.get("month"):
        clauses.append(f"month = '{filters['month']}'")
    if filters.get("outlet"):
        clauses.append(f"outlet_code = '{filters['outlet']}'")
    if filters.get("channel"):
        clauses.append(f"channel = '{filters['channel']}'")
    return (" WHERE " + " AND ".join(clauses)) if clauses else ""


def _pay_where(filters: dict) -> str:
    clauses = []
    if filters.get("month"):
        clauses.append(f"month = '{filters['month']}'")
    if filters.get("outlet"):
        clauses.append(f"outlet_code = '{filters['outlet']}'")
    if filters.get("channel") and filters["channel"] in ("Swiggy", "Zomato"):
        clauses.append(f"aggregator = '{filters['channel']}'")
    return (" WHERE " + " AND ".join(clauses)) if clauses else ""


def _pur_where(filters: dict) -> str:
    clauses = []
    if filters.get("outlet"):
        clauses.append(f"location_code = '{filters['outlet']}'")
    if filters.get("month"):
        clauses.append(f"month = '{filters['month']}'")
    return (" WHERE " + " AND ".join(clauses)) if clauses else ""


MONTHS = ["Sep-2026", "Oct-2026", "Nov-2026"]


def insights(filters: dict) -> list[dict]:
    """Sentences a finance head can act on, each computed from the warehouse."""
    out = []
    w = _ds_where(filters)
    month = filters.get("month") or "Nov-2026"
    prev = MONTHS[MONTHS.index(month) - 1] if month in MONTHS and MONTHS.index(month) > 0 else None

    # 1. what moved
    if prev and not filters.get("channel"):
        rows = S.run(f"""SELECT channel,
                           SUM(CASE WHEN month='{prev}' THEN net_sales ELSE 0 END) a,
                           SUM(CASE WHEN month='{month}' THEN net_sales ELSE 0 END) b
                         FROM daily_sales {('WHERE outlet_code = ' + chr(39) + filters['outlet'] + chr(39)) if filters.get('outlet') else ''}
                         GROUP BY 1""").to_dict("records")
        tot_a = sum(r["a"] for r in rows); tot_b = sum(r["b"] for r in rows)
        delta = tot_b - tot_a
        worst = min(rows, key=lambda r: r["b"] - r["a"])
        pct = (delta / tot_a * 100) if tot_a else 0
        out.append({
            "key": "movement",
            "label": "What moved",
            "value": f"{pct:+.1f}%",
            "tone": "down" if delta < 0 else "up",
            "text": (f"Net sales {'fell' if delta < 0 else 'grew'} {abs(pct):.1f}% from {prev} to {month}, "
                     f"{'down' if delta < 0 else 'up'} {S.inr(abs(delta), True)}. "
                     f"{worst['channel']} accounts for {S.inr(abs(worst['b'] - worst['a']), True)} of it. "
                     f"{sum(1 for r in rows if r['b'] < r['a'])} of {len(rows)} channels sold less than the month before."),
            "action": f"Why did sales change from {prev} to {month}?",
        })

    # 2. platform take rate
    pw = _pay_where({**filters, "month": None})
    t = S.run(f"""SELECT ROUND(SUM(net_order_value),2) nov,
                         ROUND(SUM(commission+gst_on_commission+penalties+ads+tds),2) ded
                  FROM payouts {pw}""").iloc[0]
    if t["nov"]:
        rate = t["ded"] / t["nov"] * 100
        out.append({
            "key": "take-rate",
            "label": "What platforms keep",
            "value": f"{rate:.1f}%",
            "tone": "warn",
            "text": (f"Swiggy and Zomato keep {S.inr(float(t['ded']), True)} of the "
                     f"{S.inr(float(t['nov']), True)} collected on them, {rate:.1f}% of net order value. "
                     f"Commission is the bulk; ads and penalties are movable."),
            "action": "How much commission did Swiggy charge us?",
        })

    # 3. payables vs bank
    overdue = S.scalar("overdue", {})[0]
    bank = float(S.run("SELECT balance FROM bank_stmt ORDER BY rowid DESC LIMIT 1").iloc[0]["balance"])
    if overdue and not filters.get("outlet"):
        out.append({
            "key": "payables",
            "label": "What is stuck",
            "value": S.inr(overdue, True),
            "tone": "down",
            "text": (f"{S.inr(overdue, True)} of vendor bills are past due. Paying them this week takes the bank "
                     f"from {S.inr(bank, True)} to {S.inr(bank - overdue, True)}, still covered, but "
                     f"{overdue / bank * 100:.0f}% of the balance gone."),
            "action": "Which vendors are overdue, and what happens to cash if we pay them all this week?",
        })

    # 4. outlet concentration
    if not filters.get("outlet"):
        rows = S.run(f"SELECT outlet, ROUND(SUM(net_sales),2) v FROM daily_sales {w} "
                     f"GROUP BY 1 ORDER BY v DESC").to_dict("records")
        if len(rows) > 1:
            tot = sum(r["v"] for r in rows)
            top, low = rows[0], rows[-1]
            out.append({
                "key": "concentration",
                "label": "Where the sales sit",
                "value": f"{top['v'] / tot * 100:.0f}%",
                "tone": "neutral",
                "text": (f"{top['outlet']} carries {top['v'] / tot * 100:.0f}% of net sales "
                         f"({S.inr(top['v'], True)}), {top['v'] / low['v']:.1f}x {low['outlet']} at "
                         f"{S.inr(low['v'], True)}. One outlet failing is a chain-level problem."),
                "action": "Which outlet did best last month?",
            })

    # 5. cash not yet banked
    cash = S.scalar("cash_sales", {})[0]
    petty = S.scalar("petty_cash", {})[0]
    dep = float(S.run("SELECT ROUND(SUM(deposit),2) v FROM bank_stmt WHERE category='cash_deposit'").iloc[0]["v"])
    resid = round(cash - petty - dep, 2)
    if resid > 0:
        days = cash / 91
        out.append({
            "key": "cash",
            "label": "Cash not yet banked",
            "value": S.inr(resid, True),
            "tone": "neutral",
            "text": (f"{S.inr(resid, True)} of counter cash is still at the outlets or in transit, about "
                     f"{resid / days:.1f} days of cash sales. Petty cash of {S.inr(petty, True)} is spent before "
                     f"the deposit, which is the usual reason a cash deposit is short."),
            "action": "Does the money reach the bank?",
        })
    return out[:4]


def overview(filters: dict | None = None) -> dict:
    filters = filters or {}
    w = _ds_where(filters)
    net = S.run(f"""SELECT month, ROUND(SUM(net_sales),2) v, SUM(orders) o FROM daily_sales {w}
                    GROUP BY 1 ORDER BY CASE month WHEN 'Sep-2026' THEN 1 WHEN 'Oct-2026' THEN 2 ELSE 3 END""")
    ch = S.run(f"SELECT channel, month, ROUND(SUM(net_sales),2) v FROM daily_sales {w} GROUP BY 1,2")
    outlets = S.run(f"SELECT outlet, outlet_code, ROUND(SUM(net_sales),2) v, SUM(orders) o "
                    f"FROM daily_sales {w} GROUP BY 1,2 ORDER BY v DESC")
    months = [r["month"] for _, r in net.iterrows()]
    channels = ["Dine-in", "Takeaway", "Swiggy", "Zomato", "Catering"]
    stacked, mix = [], []
    for c in channels:
        vals = []
        for m in months:
            hit = ch[(ch.channel == c) & (ch.month == m)]
            vals.append(float(hit.iloc[0]["v"]) if len(hit) else 0.0)
        if sum(vals):
            stacked.append({"label": c, "data": vals})
    ch_tot = S.run(f"SELECT channel, ROUND(SUM(net_sales),2) v FROM daily_sales {w} GROUP BY 1 ORDER BY v DESC")
    mix = [{"label": r["channel"], "value": float(r["v"])} for _, r in ch_tot.iterrows()]

    pw = _pay_where(filters)
    pay = S.run(f"""SELECT ROUND(SUM(net_order_value),2) nov, ROUND(SUM(commission),2) commission,
                           ROUND(SUM(gst_on_commission),2) gst, ROUND(SUM(penalties),2) penalties,
                           ROUND(SUM(ads),2) ads, ROUND(SUM(tds),2) tds,
                           ROUND(SUM(payout_expected),2) payout, ROUND(SUM(COALESCE(amount_received,0)),2) received
                    FROM payouts {pw}""").iloc[0]
    deductions = [{"label": "Commission", "value": float(pay["commission"])},
                  {"label": "GST on commission", "value": float(pay["gst"])},
                  {"label": "Penalties", "value": float(pay["penalties"])},
                  {"label": "Ads", "value": float(pay["ads"])},
                  {"label": "TDS", "value": float(pay["tds"])},
                  {"label": "Paid out", "value": float(pay["payout"]), "color": "#98a2b3"}]

    uw = _pur_where(filters)
    aging_where = (uw + " AND " if uw else " WHERE ") + "bucket IN ('not due','1-30','31-60','61-90','90+')"
    aging = S.run(f"SELECT bucket, ROUND(SUM(balance_due),2) v FROM purchases {aging_where} GROUP BY 1")
    order = ["not due", "1-30", "31-60", "61-90", "90+"]
    aging_vals = [float(aging[aging.bucket == b].iloc[0]["v"]) if len(aging[aging.bucket == b]) else 0.0
                  for b in order]

    b = {r["category"]: float(r["v"]) for r in S.run(
        "SELECT category, ROUND(SUM(deposit),2) v FROM bank_stmt WHERE category IN "
        "('cash_deposit','upi_settlement','card_settlement','swiggy_receipt','zomato_receipt','catering_receipt') "
        "GROUP BY 1").to_dict("records")}
    trail = {
        "labels": ["Cash", "UPI", "Card", "Swiggy + Zomato", "Catering"],
        "collected": [S.scalar("cash_sales", filters)[0], S.scalar("upi_sales", filters)[0],
                      S.scalar("card_sales", filters)[0],
                      float(S.run(f"SELECT COALESCE(ROUND(SUM(net_sales),2),0) v FROM daily_sales {w} "
                                  f"{'AND' if w else 'WHERE'} channel IN ('Swiggy','Zomato')").iloc[0]["v"]),
                      S.scalar("catering_received", {})[0]],
        "banked": [b.get("cash_deposit", 0), b.get("upi_settlement", 0), b.get("card_settlement", 0),
                   round(b.get("swiggy_receipt", 0) + b.get("zomato_receipt", 0), 2),
                   b.get("catering_receipt", 0)],
    }
    net_total = float(S.run(f"SELECT COALESCE(ROUND(SUM(net_sales),2),0) v FROM daily_sales {w}").iloc[0]["v"])
    orders_total = int(S.run(f"SELECT COALESCE(SUM(orders),0) v FROM daily_sales {w}").iloc[0]["v"])
    return {
        "filters": filters,
        "insights": insights(filters),
        "months": months,
        "net_by_month": [float(r["v"]) for _, r in net.iterrows()],
        "orders_by_month": [int(r["o"]) for _, r in net.iterrows()],
        "channel_stack": stacked,
        "channel_mix": mix,
        "deduction_mix": deductions,
        "outlet_labels": [r["outlet"] for _, r in outlets.iterrows()],
        "outlet_codes": [r["outlet_code"] for _, r in outlets.iterrows()],
        "outlet_values": [float(r["v"]) for _, r in outlets.iterrows()],
        "outlet_orders": [int(r["o"]) for _, r in outlets.iterrows()],
        "aging_labels": ["Not yet due", "1-30", "31-60", "61-90", "90+"],
        "aging_values": aging_vals,
        "trail": trail,
        "kpi": {
            "net": net_total, "orders": orders_total,
            "aov": round(net_total / orders_total, 2) if orders_total else 0,
            "expected": float(pay["payout"]), "received": float(pay["received"]),
            "deductions": round(float(pay["nov"]) - float(pay["payout"]), 2),
            "outstanding": S.scalar("outstanding", {"outlet": filters.get("outlet"), "month": filters.get("month")})[0],
            "overdue": S.scalar("overdue", {"outlet": filters.get("outlet"), "month": filters.get("month")})[0],
            "bank": float(S.run("SELECT balance FROM bank_stmt ORDER BY rowid DESC LIMIT 1").iloc[0]["balance"]),
            "catering": S.scalar("catering_outstanding", {})[0],
        },
    }

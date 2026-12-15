"""
ETL: messy workbook -> typed warehouse (DuckDB).

Every transformation here is deterministic. Nothing in this file calls a model.
Output: build/warehouse.duckdb plus the views the question engine queries.
"""
from __future__ import annotations

import re
import urllib.request
from datetime import date, datetime
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "karbon.xlsx"
BUILD = ROOT / "build"
AS_OF = date(2026, 11, 30)

# ---------------------------------------------------------------- outlet names
ALIASES = {
    "blr01": "BLR01", "koramangala": "BLR01", "kormangala": "BLR01",
    "blr02": "BLR02", "indiranagar": "BLR02", "indira nagar": "BLR02",
    "blr03": "BLR03", "hsr layout": "BLR03", "hsr": "BLR03",
    "blr04": "BLR04", "whitefield": "BLR04",
    "blr05": "BLR05", "jayanagar": "BLR05",
    "blr06": "BLR06", "jp nagar": "BLR06", "jpnagar": "BLR06",
    "blr07": "BLR07", "malleshwaram": "BLR07", "malleswaram": "BLR07",
    "blr08": "BLR08", "electronic city": "BLR08", "ecity": "BLR08",
    "central kitchen - bommasandra": "CK", "central kitchen": "CK", "ck": "CK",
    "staff canteen (ck)": "SC", "staff canteen": "SC", "staff canteen - ck": "SC",
}


def canon_outlet(raw):
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    key = str(raw).strip().lower()
    return ALIASES.get(key)


# ------------------------------------------------------------------- dates
ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
DMY = re.compile(r"^(\d{1,2})-(\d{1,2})-(\d{4})$")
DMS = re.compile(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{2})$")
DMON = re.compile(r"^(\d{1,2})\s+([A-Za-z]{3,})\s+(\d{4})$")


def parse_date(raw):
    """Parse the four date spellings the purchase register uses."""
    if isinstance(raw, (datetime, pd.Timestamp)):
        return raw.date(), "datetime"
    if isinstance(raw, date):
        return raw, "date"
    s = str(raw).strip()
    if not s or s.lower() in ("nan", "none"):
        return None, "empty"
    m = ISO.match(s)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3))), "YYYY-MM-DD"
    m = DMY.match(s)
    if m:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1))), "DD-MM-YYYY"
    m = DMS.match(s)
    if m:
        y = int(m.group(3))
        y += 2000 if y < 70 else 1900
        return date(y, int(m.group(2)), int(m.group(1))), "DD/MM/YY"
    m = DMON.match(s)
    if m:
        for fmt in ("%d %b %Y", "%d %B %Y"):
            try:
                return datetime.strptime(s, fmt).date(), "DD Mon YYYY"
            except ValueError:
                pass
    try:
        return pd.to_datetime(s, dayfirst=True).date(), "fallback"
    except Exception:
        return None, "unparsed"


def month_key(d):
    if d is None or (isinstance(d, float) and pd.isna(d)):
        return None
    return d.strftime("%b-%Y")


def days_overdue(due, as_of=AS_OF):
    if due is None:
        return None
    return (as_of - due).days


def bucket(od):
    if od is None:
        return "unknown"
    if od <= 0:
        return "not due"
    if od <= 30:
        return "1-30"
    if od <= 60:
        return "31-60"
    if od <= 90:
        return "61-90"
    return "90+"


# ------------------------------------------------------------------- loading
def load_raw():
    return pd.read_excel(DATA, sheet_name=None)


def outlets_df(raw):
    df = raw["Outlets"].copy()
    df.columns = [c.strip() for c in df.columns]
    return pd.DataFrame({
        "outlet_code": df["Outlet code"].astype(str).str.strip(),
        "outlet": df["Outlet"].astype(str).str.strip(),
        "address": df["Address"],
        "format": df["Format"],
        "seats": pd.to_numeric(df["Seats"], errors="coerce"),
        "swiggy_id": pd.to_numeric(df["Swiggy restaurant ID"], errors="coerce").astype("Int64"),
        "zomato_id": pd.to_numeric(df["Zomato restaurant ID"], errors="coerce").astype("Int64"),
        "upi_mid": df["UPI MID"],
        "card_mid": df["Card MID"],
        "manager": df["Outlet manager"],
        "cashiers": df["Cashiers"],
        "pos": df["POS"],
    })


def daily_sales_df(raw):
    df = raw["Daily sales"].copy()
    ren = {
        "Date": "date", "Day": "day", "Month": "month_label", "Outlet code": "outlet_code",
        "Outlet": "outlet", "Channel": "channel", "Orders": "orders",
        "Gross sales": "gross_sales", "Discounts": "discounts", "Loyalty redeemed": "loyalty",
        "Net sales": "net_sales", "GST @5%": "gst", "Total billed": "total_billed",
        "Cash": "cash", "UPI": "upi", "Card": "card",
        "Collected by aggregator / on credit": "on_credit",
        "Aggregator commission": "commission", "GST on commission": "gst_on_commission",
        "Penalties": "penalties",
    }
    df = df.rename(columns=ren)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    df = df[list(ren.values())]
    df["month"] = df["date"].map(month_key)
    df["payment_sum"] = df[["cash", "upi", "card", "on_credit"]].sum(axis=1).round(2)
    df["payment_gap"] = (df["total_billed"] - df["payment_sum"]).round(2)
    return df


def catering_df(raw):
    df = raw["Catering invoices"].copy()
    ren = {
        "Invoice no": "invoice_no", "Invoice date": "invoice_date", "Event date": "event_date",
        "Client": "client", "Billed by outlet": "billed_by_raw", "Pax": "pax",
        "Rate per plate": "rate_per_plate", "Gross": "gross", "Discount": "discount",
        "Net": "net", "GST @5%": "gst", "Invoice total": "invoice_total",
        "Credit days": "credit_days", "Due date": "due_date", "Amount received": "amount_received",
        "Received on": "received_on", "Balance": "balance", "Status": "status",
    }
    df = df.rename(columns=ren)
    for c in ("invoice_date", "event_date", "due_date"):
        df[c] = pd.to_datetime(df[c]).dt.date
    df["received_on"] = pd.to_datetime(df["received_on"], errors="coerce").dt.date
    df["month"] = df["event_date"].map(month_key)
    df["outlet_code"] = df["billed_by_raw"].map(canon_outlet)
    df["days_overdue"] = df["due_date"].map(lambda d: days_overdue(d))
    df["bucket"] = df["days_overdue"].map(bucket)
    return df


def payouts_df(raw, outlets):
    df = raw["Aggregator payouts"].copy()
    ren = {
        "Settlement ID": "settlement_id", "Aggregator": "aggregator", "Restaurant ID": "restaurant_id",
        "Period from": "period_from", "Period to": "period_to", "Orders": "orders",
        "Net order value": "net_order_value", "Commission": "commission",
        "GST on commission (18%)": "gst_on_commission", "Penalties": "penalties",
        "Ads / promotions": "ads", "TDS 194-O": "tds", "Payout expected": "payout_expected",
        "Payout date": "payout_date", "Amount received": "amount_received", "UTR": "utr",
        "Difference": "difference", "Status": "status", "Remarks": "remarks",
    }
    df = df.rename(columns=ren)
    for c in ("period_from", "period_to", "payout_date"):
        df[c] = pd.to_datetime(df[c]).dt.date
    df["month"] = df["period_to"].map(month_key)
    rid_to_outlet = {}
    for _, r in outlets.iterrows():
        if pd.notna(r["swiggy_id"]):
            rid_to_outlet[int(r["swiggy_id"])] = r["outlet_code"]
        if pd.notna(r["zomato_id"]):
            rid_to_outlet[int(r["zomato_id"])] = r["outlet_code"]
    df["outlet_code"] = df["restaurant_id"].astype(int).map(rid_to_outlet)
    df["recomputed_payout"] = (
        df["net_order_value"] - df["commission"] - df["gst_on_commission"]
        - df["penalties"] - df["ads"] - df["tds"]
    ).round(2)
    df["payout_check_gap"] = (df["payout_expected"] - df["recomputed_payout"]).round(2)
    return df


def vendors_df(raw):
    df = raw["Vendors"].copy()
    ren = {
        "Vendor ID": "vendor_id", "Vendor name": "vendor", "Category": "category",
        "Status": "status", "GSTIN": "gstin", "Area": "area", "Credit days": "credit_days",
        "Contact person": "contact", "Phone": "phone", "Bank": "bank",
        "Account no": "account_no", "Onboarded on": "onboarded_on",
    }
    df = df.rename(columns=ren)
    df["onboarded_on"] = pd.to_datetime(df["onboarded_on"], errors="coerce").dt.date
    return df


def purchases_df(raw):
    df = raw["Purchase invoices"].copy()
    ren = {
        "Vendor invoice no": "invoice_no", "Invoice date": "invoice_date_raw",
        "Vendor ID": "vendor_id", "Vendor name (as on bill)": "vendor_name_raw",
        "Vendor GSTIN": "vendor_gstin", "Bill to": "bill_to_raw", "Category": "category",
        "Description": "description", "Taxable value": "taxable_value", "GST rate": "gst_rate",
        "CGST": "cgst", "SGST": "sgst", "IGST": "igst", "Invoice total": "invoice_total",
        "Due date": "due_date", "Amount paid": "amount_paid", "Balance due": "balance_due",
        "Payment status": "payment_status", "Payment ref": "payment_ref",
    }
    df = df.rename(columns=ren)
    parsed = df["invoice_date_raw"].map(parse_date)
    df["invoice_date"] = [p[0] for p in parsed]
    df["date_format"] = [p[1] for p in parsed]
    df["due_date"] = pd.to_datetime(df["due_date"]).dt.date
    df["month"] = df["invoice_date"].map(month_key)
    df["location_code"] = df["bill_to_raw"].map(canon_outlet)
    df["days_overdue"] = df["due_date"].map(lambda d: days_overdue(d))
    df["bucket"] = df["days_overdue"].map(bucket)
    df["gst_computed"] = (df["taxable_value"] * df["gst_rate"]).round(2)
    df["gst_declared"] = (df["cgst"].fillna(0) + df["sgst"].fillna(0) + df["igst"].fillna(0)).round(2)
    df["gst_gap"] = (df["gst_computed"] - df["gst_declared"]).round(2)
    df["total_computed"] = (df["taxable_value"] + df["gst_declared"]).round(2)
    df["total_gap"] = (df["invoice_total"] - df["total_computed"]).round(2)
    return df


def payables_df(raw):
    """The Vendor payables tab has a title row and a blank row before the header."""
    raw_df = raw["Vendor payables"]
    hdr = None
    for i in range(min(8, len(raw_df))):
        row = [str(x).strip() for x in raw_df.iloc[i].tolist() if pd.notna(x)]
        if row and row[0] == "Vendor ID":
            hdr = i
            break
    df = raw_df.iloc[hdr + 1:].copy()
    df.columns = [str(c).strip() for c in raw_df.iloc[hdr].tolist()]
    df = df[df["Vendor ID"].notna()].copy()
    df = df[df["Vendor ID"].astype(str).str.strip().str.lower() != "total"].copy()
    num = ["Credit days", "No. of bills", "Invoiced", "Paid", "Outstanding", "Not yet due",
           "Overdue 1-30 days", "Overdue 31-60 days", "Overdue 61-90 days", "Overdue 90+ days"]
    for c in num:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    ren = {
        "Vendor ID": "vendor_id", "Vendor name": "vendor", "Category": "category",
        "Credit days": "credit_days", "No. of bills": "bills", "Invoiced": "invoiced",
        "Paid": "paid", "Outstanding": "outstanding", "Not yet due": "not_due",
        "Overdue 1-30 days": "od_1_30", "Overdue 31-60 days": "od_31_60",
        "Overdue 61-90 days": "od_61_90", "Overdue 90+ days": "od_90p",
    }
    df = df.rename(columns=ren)
    return df[list(ren.values())]


def petty_cash_df(raw):
    df = raw["Petty cash"].copy()
    ren = {"Date": "date", "Outlet": "outlet_raw", "Item": "item", "Paid to": "paid_to",
           "Amount": "amount", "Bill available": "bill_available", "Paid by (cashier)": "cashier"}
    df = df.rename(columns=ren)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    df["month"] = df["date"].map(month_key)
    df["outlet_code"] = df["outlet_raw"].map(canon_outlet)
    df["has_bill"] = df["bill_available"].astype(str).str.strip().str.lower().eq("yes")
    return df


def cash_variance_df(raw):
    df = raw["Cash-UPI variance"].copy()
    ren = {
        "Date": "date", "Outlet": "outlet_raw", "Cashier": "cashier",
        "Cash as per POS": "cash_pos", "UPI as per POS": "upi_pos",
        "Cash counted at closing": "cash_counted", "UPI as per payment app report": "upi_app",
        "Cash difference": "cash_diff", "UPI difference": "upi_diff",
        "Net difference": "net_diff", "Cashier remarks": "remarks",
    }
    df = df.rename(columns=ren)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    df["month"] = df["date"].map(month_key)
    df["outlet_code"] = df["outlet_raw"].map(canon_outlet)
    df["cash_diff_check"] = (df["cash_counted"] - df["cash_pos"]).round(2)
    df["upi_diff_check"] = (df["upi_app"] - df["upi_pos"]).round(2)
    df["net_check"] = (df["cash_diff_check"] + df["upi_diff_check"]).round(2)
    return df


def bank_accounts_df(raw):
    df = raw["Bank accounts"].copy()
    ren = {"Account": "account", "Bank": "bank", "Branch": "branch", "Account no": "account_no",
           "IFSC": "ifsc", "Type": "type", "Used for": "used_for",
           "Opening balance 1 Sep 2026": "opening_balance"}
    return df.rename(columns=ren)


CAT_RULES = [
    ("opening", r"^OPENING BALANCE"),
    ("card_settlement", r"^MERCHANT SETTL"),
    ("upi_settlement", r"^UPI SETTLEMENT"),
    ("swiggy_receipt", r"NEFT CR-SWIGGY"),
    ("zomato_receipt", r"NEFT CR-ZOMATO"),
    ("catering_receipt", r"^NEFT CR-(?!SWIGGY|ZOMATO)"),
    ("cash_deposit", r"^CASH DEP"),
    ("vendor_payment", r"^(NEFT DR|IMPS DR|RTGS DR)"),
    ("rent", r"^SI-RENT"),
    ("salary", r"BULK SALARY"),
    ("utilities", r"BILLPAY"),
    ("gst", r"^GST"),
    ("charges", r"^CHGS"),
]


def bank_stmt_df(raw, outlets):
    df = raw["Bank statement"].copy()
    ren = {"Txn date": "date", "Value date": "value_date", "Narration": "narration",
           "Ref no": "ref", "Withdrawal (Dr)": "withdrawal", "Deposit (Cr)": "deposit",
           "Balance": "balance"}
    df = df.rename(columns=ren)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    df["value_date"] = pd.to_datetime(df["value_date"]).dt.date
    df["month"] = df["date"].map(month_key)
    df["withdrawal"] = pd.to_numeric(df["withdrawal"], errors="coerce").fillna(0.0)
    df["deposit"] = pd.to_numeric(df["deposit"], errors="coerce").fillna(0.0)

    def categorise(n):
        for name, rx in CAT_RULES:
            if re.search(rx, n):
                return name
        return "other"

    df["category"] = df["narration"].map(categorise)

    mid_to_outlet = {}
    for _, r in outlets.iterrows():
        if pd.notna(r["card_mid"]):
            mid_to_outlet[str(r["card_mid"])] = r["outlet_code"]
        if pd.notna(r["upi_mid"]):
            mid_to_outlet[str(r["upi_mid"])] = r["outlet_code"]

    def outlet_from_narration(n):
        m = re.search(r"\b(PTM\d{7})\b", n)
        if m:
            return mid_to_outlet.get(m.group(1))
        m = re.search(r"MERCHANT SETTL (\d{8})", n)
        if m:
            return mid_to_outlet.get(m.group(1))
        m = re.search(r"CASH DEP (.*?) - BLR\d", n)
        if m:
            return canon_outlet(m.group(1))
        m = re.search(r"SI-RENT-(.*?) PREMISES", n)
        if m:
            return canon_outlet(m.group(1))
        return None

    df["outlet_code"] = df["narration"].map(outlet_from_narration)

    def doc_ref(n):
        m = re.search(r"(NO/CAT/\d+)", n)
        return m.group(1) if m else None

    df["doc_ref"] = df["narration"].map(doc_ref)

    def counterparty(n):
        m = re.match(r"^(?:NEFT|IMPS|RTGS) (?:CR|DR)-(.*?)-", n)
        if m:
            return m.group(1).strip()
        m = re.match(r"^CASH DEPOSIT BY (.*)$", n)
        if m:
            return m.group(1).strip()
        return None

    df["counterparty"] = df["narration"].map(counterparty)
    df = df.reset_index(drop=True)
    prev = df["balance"].shift(1)
    prev.iloc[0] = df.loc[0, "balance"] - df.loc[0, "deposit"] + df.loc[0, "withdrawal"]
    df["balance_check"] = (prev + df["deposit"] - df["withdrawal"] - df["balance"]).round(2)
    return df


VIEWS = """
CREATE OR REPLACE VIEW v_net_by_outlet_month AS
SELECT outlet_code, outlet, month, SUM(net_sales) AS net_sales, SUM(gross_sales) AS gross_sales,
       SUM(orders) AS orders
FROM daily_sales GROUP BY 1,2,3;

CREATE OR REPLACE VIEW v_net_by_channel_month AS
SELECT channel, month, SUM(net_sales) AS net_sales, SUM(gross_sales) AS gross_sales, SUM(orders) AS orders
FROM daily_sales GROUP BY 1,2;

CREATE OR REPLACE VIEW v_payout_by_agg_month AS
SELECT aggregator, month,
       COUNT(*) AS settlements, SUM(orders) AS orders,
       ROUND(SUM(net_order_value),2) AS net_order_value,
       ROUND(SUM(commission),2) AS commission,
       ROUND(SUM(gst_on_commission),2) AS gst_on_commission,
       ROUND(SUM(penalties),2) AS penalties,
       ROUND(SUM(ads),2) AS ads,
       ROUND(SUM(tds),2) AS tds,
       ROUND(SUM(payout_expected),2) AS payout_expected,
       ROUND(SUM(COALESCE(amount_received,0)),2) AS received,
       ROUND(SUM(COALESCE(difference,0)),2) AS difference
FROM payouts GROUP BY 1,2;

CREATE OR REPLACE VIEW v_pos_agg_month AS
SELECT channel AS aggregator, month,
       SUM(net_sales) AS pos_net_sales, SUM(gross_sales) AS pos_gross_sales, SUM(orders) AS pos_orders,
       ROUND(SUM(commission),2) AS pos_commission,
       ROUND(SUM(gst_on_commission),2) AS pos_gst_on_commission,
       SUM(penalties) AS pos_penalties
FROM daily_sales WHERE channel IN ('Swiggy','Zomato') GROUP BY 1,2;

CREATE OR REPLACE VIEW v_agg_vs_pos_outlet_month AS
WITH pos AS (
  SELECT channel AS aggregator, outlet_code, month,
         SUM(net_sales) AS pos_net_sales, SUM(orders) AS pos_orders,
         ROUND(SUM(commission),2) AS pos_commission
  FROM daily_sales WHERE channel IN ('Swiggy','Zomato') GROUP BY 1,2,3
), pay AS (
  SELECT aggregator, outlet_code, month,
         SUM(net_order_value) AS payout_net_order_value, SUM(orders) AS payout_orders,
         ROUND(SUM(payout_expected),2) AS payout_expected,
         ROUND(SUM(COALESCE(amount_received,0)),2) AS received,
         ROUND(SUM(commission),2) AS payout_commission
  FROM payouts GROUP BY 1,2,3
)
SELECT COALESCE(pos.aggregator,pay.aggregator) AS aggregator,
       COALESCE(pos.outlet_code,pay.outlet_code) AS outlet_code,
       COALESCE(pos.month,pay.month) AS month,
       pos.pos_net_sales, pay.payout_net_order_value,
       ROUND(COALESCE(pos.pos_net_sales,0)-COALESCE(pay.payout_net_order_value,0),2) AS gap_net,
       pos.pos_orders, pay.payout_orders,
       COALESCE(pos.pos_orders,0)-COALESCE(pay.payout_orders,0) AS gap_orders,
       pos.pos_commission, pay.payout_commission, pay.payout_expected, pay.received
FROM pos FULL OUTER JOIN pay
  ON pos.aggregator=pay.aggregator AND pos.outlet_code=pay.outlet_code AND pos.month=pay.month;

CREATE OR REPLACE VIEW v_payables_recomputed AS
SELECT vendor_id,
       MAX(vendor_name_raw) AS vendor,
       ROUND(SUM(invoice_total),2) AS invoiced,
       ROUND(SUM(amount_paid),2) AS paid,
       ROUND(SUM(balance_due),2) AS outstanding,
       ROUND(SUM(CASE WHEN bucket='not due' THEN balance_due ELSE 0 END),2) AS not_due,
       ROUND(SUM(CASE WHEN bucket='1-30' THEN balance_due ELSE 0 END),2) AS od_1_30,
       ROUND(SUM(CASE WHEN bucket='31-60' THEN balance_due ELSE 0 END),2) AS od_31_60,
       ROUND(SUM(CASE WHEN bucket='61-90' THEN balance_due ELSE 0 END),2) AS od_61_90,
       ROUND(SUM(CASE WHEN bucket='90+' THEN balance_due ELSE 0 END),2) AS od_90p,
       COUNT(*) AS bills, MIN(due_date) AS earliest_due
FROM purchases GROUP BY 1;

CREATE OR REPLACE VIEW v_cash_position AS
SELECT
 (SELECT ROUND(SUM(balance_due),2) FROM purchases) AS vendor_payables,
 (SELECT ROUND(SUM(balance),2) FROM catering) AS catering_receivable,
 (SELECT ROUND(SUM(payout_expected),2) FROM payouts WHERE status IN ('Not received','Pending - not yet due')) AS payouts_not_received,
 (SELECT ROUND(-SUM(difference),2) FROM payouts WHERE status='Short received') AS aggregator_short_receipts,
 (SELECT balance FROM bank_stmt ORDER BY rowid DESC LIMIT 1) AS bank_closing_balance;
"""


def write_db(tables, db_path):
    if db_path.exists():
        db_path.unlink()
    con = duckdb.connect(str(db_path))
    for name, df in tables.items():
        con.register("tmp_df", df)
        con.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM tmp_df")
        con.unregister("tmp_df")
    con.execute(VIEWS)
    con.close()


SHEET_ID = "17kQmGAKML2g-cF11Wo2IU6lMLb4tf30anKvZeFzTJ9I"


def ensure_workbook():
    """The workbook is the company's own export, so it is not committed here.
    If data/karbon.xlsx is missing, pull the same view-only sheet the assignment links."""
    if DATA.exists():
        return
    DATA.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=xlsx"
    print("data/karbon.xlsx not found, fetching the assignment sheet")
    with urllib.request.urlopen(url, timeout=60) as r:
        DATA.write_bytes(r.read())
    print(f"  saved {DATA.stat().st_size} bytes")


def main():
    BUILD.mkdir(exist_ok=True)
    ensure_workbook()
    raw = load_raw()
    outlets = outlets_df(raw)
    tables = {
        "outlets": outlets,
        "daily_sales": daily_sales_df(raw),
        "catering": catering_df(raw),
        "payouts": payouts_df(raw, outlets),
        "vendors": vendors_df(raw),
        "purchases": purchases_df(raw),
        "payables_sheet": payables_df(raw),
        "petty_cash": petty_cash_df(raw),
        "cash_variance": cash_variance_df(raw),
        "bank_accounts": bank_accounts_df(raw),
        "bank_stmt": bank_stmt_df(raw, outlets),
    }
    db = BUILD / "warehouse.duckdb"
    write_db(tables, db)
    print(f"wrote {db}")
    for k, v in tables.items():
        print(f"  {k:14s} {v.shape[0]:5d} rows")


if __name__ == "__main__":
    main()

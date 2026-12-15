"""Regression suite: every scripted question must route to the right handler and
must pass every live check it carries."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import engine  # noqa: E402

CASES = [
    ("How much did Zomato pay us in October, and does it match our sales?", "reconcile"),
    ("Which vendors haven't we paid, and how much do we owe them?", "payables"),
    ("Which outlet did best last month?", "best_outlet"),
    ("Compare Zomato payouts to sales for each outlet in October", "gap_by_outlet"),
    ("Which vendors are overdue, and what happens to cash if we pay them all this week?", "overdue_cash"),
    ("Which vendors are overdue?", "overdue_vendors"),
    ("How much commission did Swiggy charge us?", "deductions"),
    ("What was our cash variance in November?", "cash_variance"),
    ("How much petty cash did we spend?", "petty_cash"),
    ("Does the money reach the bank?", "money_trail"),
    ("What is our bank balance?", "bank"),
    ("How much did we spend on vegetables?", "purchases"),
    ("Top 5 vendors by spend", "top_vendors"),
    ("How much GST did we pay?", "gst"),
    ("Why did sales fall?", "why"),
    ("Show me daily sales for Koramangala in October", "trend"),
    ("What was our net sales in September?", "sales"),
    ("How much catering is still unpaid?", "catering"),
    ("How many orders did we take in November?", "orders"),
    ("How much did Swiggy pay us in September?", "payout"),
]


def main():
    engine.boot()
    failures = []
    for q, want in CASES:
        sess = {}
        p = engine.ask(q, sess)
        ok_intent = p["intent"] == want
        bad = [c for c in p.get("checks", []) if c["pass"] is False]
        if not ok_intent or bad:
            failures.append((q, want, p["intent"], [(c["label"], c["expected"], c["actual"]) for c in bad]))
        print(f"{'ok ' if ok_intent and not bad else 'FAIL'} {p['intent']:15s} {p['headline']['value'][:20]:20s} {q[:60]}")
    sess = {}
    engine.ask("How much did Zomato pay us in October?", sess)
    f1 = engine.ask("and for September?", sess)
    f2 = engine.ask("break that down by outlet", sess)
    print("follow-up 1:", f1["headline"]["label"], "|", f1["headline"]["value"])
    print("follow-up 2:", f2["headline"]["label"], "|", f2["headline"]["value"])
    print()
    if failures:
        for f in failures:
            print("FAILED:", f)
        sys.exit(1)
    print(f"all {len(CASES)} questions passed")


if __name__ == "__main__":
    main()

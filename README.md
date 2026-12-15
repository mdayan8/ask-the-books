# Ask the books — a natural-language interface over a restaurant chain's finance data

Namma Oota Kitchens, 8 outlets in Bengaluru, 1 September to 30 November 2026. You ask a
question in plain English and get the answer, with the tab it came from, the rows behind it,
and the SQL that ran. It is built for a finance head who does not want another dashboard.

**The whole design serves one requirement: every number has to match the sheet.** So no
language model ever produces a number here. A question is parsed into a query, the query runs
against a typed copy of the workbook, and the result is re-derived a second time by separate
code before it is shown. If the two disagree, the answer says so instead of showing the number.

```
python3 src/etl.py            # workbook -> typed warehouse (DuckDB)
python3 src/server.py         # web app on http://127.0.0.1:8000
python3 src/telegram_bot.py --token <bot token>   # same engine, Telegram channel
python3 tests/test_questions.py                   # 20 scripted questions, every check must pass
python3 tests/test_telegram.py                    # channel path, against a stub Bot API
```

Nothing is paid for and nothing calls an API at answer time. Dependencies: `pandas`,
`duckdb`, `openpyxl` (build) and `matplotlib` (charts on the chat channels). The web UI pulls
Chart.js and the Inter font from their public CDNs, so the browser needs a connection the first
time it loads; the numbers never leave the machine.

The workbook is the company's own export, so it is not committed here. If `data/karbon.xlsx`
is absent, the ETL fetches the same view-only Google Sheet the assignment links and saves it
there, so a fresh clone runs with nothing but `pip install -r requirements.txt && python
src/etl.py`.

---

## The finding worth reading first

The assignment's own example question is "How much did Zomato pay us in October, and does it
match our sales?". The naive answer is wrong, and it is wrong in a way that looks like money
missing.

| View | POS net sales | Zomato statements | Gap |
|---|---|---|---|
| Calendar month, October 2026 | ₹28,83,611.00 | ₹26,00,538.00 | **₹2,83,073.00** |
| Each settlement's own dates | ₹26,00,538.00 | ₹26,00,538.00 | **₹0.00** |

The statements are weekly, Monday to Sunday, and labelled by the week ending. Two of those
weeks straddle the month end, so a month-on-month comparison silently moves sales between
periods. Sum the POS over exactly the days each statement covers and the two agree to the
rupee, on value and on order count (6,446 both sides). The real answer to "does it match our
sales?" is yes, and the ₹2,83,073 is a calendar boundary, not a shortfall.

The same alignment closes every outlet, which is the bonus question "compare Zomato payouts to
sales for each outlet in October, which gap is biggest?": the biggest apparent gap is
Koramangala at ₹46,838, and the real gap is zero everywhere.

Once that is settled, the money question becomes answerable: of ₹26,00,538 collected on
Zomato in those weeks, ₹5,20,107.60 commission, ₹93,619.36 GST on commission, ₹8,950
penalties, ₹28,000 ads and ₹2,600.54 TDS never reaches the bank. ₹19,47,260.50 is payable,
₹18,90,898.65 has landed.

---

## How a number gets to the screen

1. **Load** (`src/etl.py`). All 13 tabs are read and repaired, deterministically.
2. **Parse** (`src/nlp.py`). The question maps to a measure, a dimension and filters. Fixed
   vocabulary, no model, so the same question always produces the same query. If it cannot
   place the question it says so and offers questions that work.
3. **Query** (`src/semantic.py`). One SQL statement against the warehouse, built when you ask.
   Nothing is pre-computed into a report.
4. **Check** (`src/verify.py`, plus the identity checks inside `src/answers.py`). A second
   implementation — pandas straight off the raw sheet, its own date parsing, no shared code
   with the loader — recomputes the same figure and must agree to the rupee. Where a figure
   has an internal identity, that is checked too.
5. **Show**. The answer carries its tabs, filters, row count, steps and SQL. "Where this came
   from" opens the whole trail.

Five identities are re-checked row by row on every page load:

| Identity | Rows | Breaks |
|---|---|---|
| Daily sales: cash + UPI + card + aggregator = total billed | 2,946 | 0 |
| Settlements: net order value − commission − GST − penalties − ads − TDS = payout expected | 208 | 0 |
| Purchases: taxable value + GST = invoice total | 150 | 0 |
| Bank: previous balance + deposits − withdrawals = printed balance | 2,087 | 0 |
| Cash-UPI: cash difference + UPI difference = net difference | 159 | 0 |

Three reconciliations the workbook does not do itself:

* **POS → settlement statement.** Each statement against the POS for its own dates: zero gap.
* **Settlement statement → bank.** 96 Swiggy and 94 Zomato NEFT credits equal, to the rupee,
  the amounts marked received on the statements (₹62,50,597.25 and ₹54,98,565.68).
* **Purchase register → bank.** Vendor payments in the statement equal "paid" on the bills,
  ₹65,81,937.80.

And the money trail end to end: ₹4,55,17,676.50 collected across counters, platforms and
catering clients; ₹3,90,86,438.75 credited to the bank; the ₹64.3L difference explained as
₹45.7L platform deductions, ₹14.2L catering not yet collected, and ₹4.4L of settlement timing
at the period end (counter cash not yet banked plus the last day of UPI and card settlements).

---

## What is messy in the workbook, and what was done about it

The sheet warns that names are spelled differently across tabs, some fields are blank, one date
column mixes formats and bank narrations are cut short. These are the ones that change a number.

| What | Extent | What the loader does |
|---|---|---|
| Four date spellings in the purchase register | 110 ISO, 13 `DD-MM-YYYY`, 12 `DD/MM/YY`, 15 `DD Mon YYYY` | One parser for all four; the format used is recorded per bill |
| The same shop spelled several ways | 16 spellings in petty cash for 8 outlets (Koramangala / BLR01), 11 in cash variance (Kormangala, Indira Nagar) | Alias map to outlet codes; the original spelling is kept for display |
| The same vendor spelled several ways | 89 names on bills for 50 vendor IDs | Grouped on Vendor ID, name shown as on the bill |
| Two-row header in Vendor payables | Title row, blank row, then header | Header located by content, `Total` row dropped |
| Bank narrations carry the category only in text, truncated | 2,087 lines | 13 patterns classified, outlet recovered from the MID in the narration |
| Settlements that never arrived | 18 statements, ₹11,18,173.11 | Reported as not received / not yet due, never as received |
| Settlements that arrived short | 7 statements, ₹15,710.00 | Difference kept per statement with its remark |
| Missing GSTINs | 9 vendors, 26 bills | Flagged; input credit on those bills cannot be claimed without chasing the bill |
| Counter cash that does not match the POS | 159 days, net ₹12,370 short | Cash and UPI differences kept apart, because most rows are a payment keyed on the wrong instrument |
| Catering receivables | 34 invoices, ₹14,20,172.60 outstanding | Aged from the due date; receipts matched by invoice number in the bank narration |

---

## Questions it answers

Scripted and tested (`tests/test_questions.py`), including everything the assignment names:

* How much did Zomato pay us in October, and does it match our sales?
* Which vendors haven't we paid, and how much do we owe them?
* Which outlet did best last month?
* Compare Zomato payouts to sales for each outlet in October
* Which vendors are overdue, and what happens to cash if we pay them all this week?
* Does the money reach the bank? · What is our bank balance? · How much GST did we pay?
* How much commission did Swiggy charge us? · What was our cash variance in November?
* How much did we spend on vegetables? · Top 5 vendors by spend · Why did sales fall?
* Show me daily sales for Koramangala in October · How much catering is still unpaid?

Follow-ups keep context: "and for September?", "break that down by outlet", "what about
Whitefield?" re-run the previous question with the change. The web UI keeps the session; the
Telegram adapter keeps it per chat.

---

## The channel

The assignment asks for a channel a customer already uses. Two front ends share one engine:

* **Web** (`src/server.py`) — chat, answer cards, charts, a provenance drawer, an overview
  dashboard and a data-quality page. This is the demo and the live link.

Live app: <https://ask-the-books.onrender.com> (free instance, sleeps after about fifteen
minutes idle, so the first load can take thirty to fifty seconds).
Recording: <https://github.com/mdayan8/ask-the-books/releases/download/v1.2-demo/2-ask-the-books-demo-v3.mp4>
— silent, 1280x800, recorded against the live app, four questions answered and the overview
walked through.
* **Telegram** (`src/telegram_bot.py`) — long-polls the Bot API, so it needs no open port or
  webhook. It answers with the headline, the narrative, the checks, and a chart rendered as a
  picture. `tests/test_telegram.py` runs the adapter end to end against a stub Bot API, so the
  path is proven without a token; putting a real bot token in `--token` is the only step to go
  live. Creating a bot costs nothing (BotFather, two minutes).

Voice notes: the adapter recognises them and replies that transcription needs a speech-to-text
key on the server. I did not ship a transcription key, so I would rather say so than pretend.

---

## Design notes: what was taken from where

The interface was rebuilt against references rather than invented, and this is the record of what
came from where.

* **Hierarchy and filters (Toast, Ramp/Brex via Masterly's fintech dashboard teardown).** Toast's
  weekly reporting dashboard puts the period and comparison filters at the top of the page and
  leads with a Key Metrics strip before the per-area detail, with a percent change against the
  comparison period on each metric. Ramp and Brex are cited as the high-density end of the
  spectrum for finance teams. Taken: a sticky filter bar (period, outlet, channel) that drives
  every number on the page and every answer, a six-metric strip with month-on-month change, and
  insight sentences above the charts rather than a wall of tiles.
  Sources: support.toasttab.com/en/article/How-to-Use-the-Toast-Reporting-Dashboard;
  themasterly.com/blog/fintech-dashboard-design-guide
* **Donut charts (PatternFly chart guidelines).** PatternFly's rule is that a donut represents
  parts of a whole that sum to 100%, no more than about six segments, a tooltip that names the
  segment and its value, a centre label carrying the total, and a legend that reports each
  value rather than being decorative. Taken: channel mix and platform deductions are donuts with
  the total in the centre, rupee value and percentage in the legend, and three-pixel segment
  padding. Source: patternfly.org/components/charts/donut-chart/design-guidelines/
* **Card type chosen by the shape of the result.** Every answer carries a `presentation` field in
  the query spec, set by the handler rather than by a model: `kpi` for a single figure with a
  period comparison, `ranking` for a sorted comparison, `share` for parts of a whole, `grouped`
  for two measures side by side, `table` for a list with a total row, `trend` for movement over
  time, `waterfall` for a bridge from one number to another. The same question always produces
  the same card.
* **Tables (Mercury/Ramp convention).** Lists end in a totals row, and rows that are past due
  carry a marker down the left edge instead of a colour wash.

Chart rendering is Chart.js with a custom value-label plugin and a centre-label plugin, so the
numbers sit on the chart instead of in a legend you have to decode. Everything is keyboard and
pointer interactive: filters, tabs, table rows, donut segments and bars all set the filter, and
every interactive element has a hover state.

---

## Assumptions I made (as the assignment invites)

* "Last month" means **November 2026**, because the data ends on 30 November.
* Aging and payables are as of **30 November 2026**, the workbook's own as-of date.
* A settlement belongs to the month of its **period end**, which is how the workbook labels it.
* Counter cash deposits are compared **net of petty cash**, since cashiers pay small bills from
  the counter before banking.
* Catering "collected" is the register's Amount received; it matches the client NEFT credits in
  the bank exactly, so the two sources agree.
* Locations beyond the 8 outlets (Central Kitchen, Staff Canteen) are kept as separate payers
  in purchases, because that is how the bills are addressed.

## Limits, stated plainly

* Wording is handled by a parser with a fixed vocabulary, not by a model. Unusual phrasing gets
  a list of questions that work rather than an invented number. That is a deliberate trade:
  correctness first.
* The web demo is typed. Voice notes are wired to a transcription hook and need a key.
* Nothing is cached between questions; re-running the loader picks up a changed workbook.
* This is a demo of a question-answering layer, not a bookkeeping system: it reads the
  workbook, it does not write back to it.

## How AI tools were used

Built with AI coding assistance (Claude), which the assignment allows as long as it is
disclosed. Concretely: the AI wrote most of the code, under direction, and every design
decision is written down here so it can be reviewed. What the AI does **not** do is answer
questions: at runtime there is no model in the path. The parser is deterministic, the numbers
come from SQL, and a second implementation re-derives each headline figure. The checks are the
reason that separation is believable rather than a claim — run `python3 tests/test_questions.py`
and every one of them has to pass.

## Repo layout

```
data/karbon.xlsx        the workbook as supplied (view-only Google Sheet, exported); not committed
src/etl.py              messy workbook -> typed warehouse, plus the SQL views
src/semantic.py         measures, dimensions, SQL builder, Indian number formatting
src/nlp.py              deterministic question parser and intent router
src/answers.py          the answer handlers: headline, narrative, table, chart, checks
src/verify.py           the independent recomputation, pandas straight off the sheet
src/quality.py          the data-quality findings and the overview numbers
src/server.py           HTTP server for the web UI and the JSON API
src/telegram_bot.py     the Telegram channel adapter
web/                    the UI: one page, vanilla JS, Chart.js from CDN
tests/                  scripted questions and the channel test
```

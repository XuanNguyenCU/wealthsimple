# Wealthsimple Ops Copilot (CSV-based) — Product Prototype MVP

This MVP turns exported Wealthsimple **monthly statement transactions CSVs** into a normalized ledger and generates:
- `daily_brief.md` (operator view for the last N days)
- `monthly_summary.md`
- `anomaly_report.md` + `anomaly_report.csv`
- `action_pack.md` (draft checklist; **you** execute anything irreversible)
- `images/*.png` trend graphs
- a local static **HTML/CSS UI** (no hosting required)

## Safety boundary (critical)
This project is **read-only** and **does not** log into Wealthsimple.
It **never executes trades or transfers**. It drafts recommendations and flags items for human review.

## Quickstart

### 1) Create a venv and install deps
```bash
python -m venv .venv
# mac/linux
. .venv/bin/activate
# windows
.venv\Scripts\activate

pip install -r requirements.txt
```

### 2) Put your CSV exports in a folder
Example:
```text
exports/
  TFSA-monthly-statement-transactions-....csv
  FHSA-monthly-statement-transactions-....csv
  Non-registered-monthly-statement-transactions-....csv
  Chequing-monthly-statement-transactions-....csv
```

### 3) Run end-to-end (one command)
```bash
python -m ops_copilot.cli run -i exports/
```

This writes everything to `./ops_copilot_out/` and opens the generated site in your default browser.

Common options:
```bash
# choose output directory
python -m ops_copilot.cli run -i exports/ -o my_copilot_out/

# customize the site title
python -m ops_copilot.cli run -i exports/ --title "My Wealthsimple Ops"

# do not auto-open browser
python -m ops_copilot.cli run -i exports/ --no-open
```

### Advanced: run steps separately
```bash
python -m ops_copilot.cli ingest -i exports/ -o data/ledger.csv
python -m ops_copilot.cli feedback-init -p data/feedback.csv
python -m ops_copilot.cli report -l data/ledger.csv -o reports/ -f data/feedback.csv --days 7
python -m ops_copilot.cli ui -r reports/ -o site/
```

## Feedback loop (how to use)
`data/feedback.csv` schema:
- `event_id`: from anomaly table
- `kind`: anomaly kind (e.g., `amount_outlier`)
- `verdict`: `false_positive` / `expected` / `confirmed`
- `note`: optional
- `timestamp`: optional

Rows marked `false_positive` or `expected` will be suppressed from future anomaly/action outputs.

## Notes / limitations
- Concentration risk alerts are **transaction-activity based** (BUY/SELL notional by symbol). For portfolio-level concentration you need holdings snapshots (future upgrade).
- Contribution tracking is **heuristic** based on cash-in rows in statement exports; it does not know CRA room.

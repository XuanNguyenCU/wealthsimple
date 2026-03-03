from __future__ import annotations

import argparse
import webbrowser
from pathlib import Path
from typing import List, Optional

import pandas as pd

from .ingest import load_wealthsimple_csvs
from .reports import write_reports
from .feedback import init_feedback_file
from .brief import generate_daily_brief
from .ui import build_static_site


def cmd_ingest(args: argparse.Namespace) -> int:
    inputs: List[str] = []
    for p in args.input:
        path = Path(p)
        if path.is_dir():
            inputs.extend([str(x) for x in path.glob("*.csv")])
        else:
            inputs.append(str(path))

    res = load_wealthsimple_csvs(inputs)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    res.ledger.to_csv(out, index=False)

    print(f"Wrote ledger: {out} ({len(res.ledger)} rows)")
    if res.warnings:
        print("\nWarnings:")
        for w in res.warnings:
            print(f" - {w}")
    return 0


def _load_ledger(path: str | Path) -> pd.DataFrame:
    ledger_path = Path(path)
    if not ledger_path.exists():
        raise SystemExit(f"Ledger not found: {ledger_path}")
    ledger = pd.read_csv(ledger_path)
    ledger["date"] = pd.to_datetime(ledger["date"], errors="coerce")
    ledger = ledger[ledger["date"].notna()].copy()
    return ledger


def cmd_report(args: argparse.Namespace) -> int:
    ledger = _load_ledger(args.ledger)
    outputs = write_reports(
        ledger,
        args.out_dir,
        feedback_path=args.feedback,
        days_for_daily_brief=int(args.days),
    )
    print("Wrote reports:")
    for k, v in outputs.items():
        print(f" - {k}: {v}")
    return 0


def cmd_feedback_init(args: argparse.Namespace) -> int:
    p = init_feedback_file(args.path)
    print(f"Feedback file ready: {p}")
    print("Schema: event_id, kind, verdict, note, timestamp")
    return 0


def cmd_daily_brief(args: argparse.Namespace) -> int:
    ledger = _load_ledger(args.ledger)
    brief = generate_daily_brief(ledger, days=int(args.days), feedback_path=args.feedback)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(brief, encoding="utf-8")
    print(f"Wrote daily brief: {out}")
    return 0


def cmd_ui(args: argparse.Namespace) -> int:
    pages = build_static_site(args.reports_dir, args.out_dir, title=args.title)
    print("Wrote UI:")
    for k, v in pages.items():
        print(f" - {k}: {v}")
    print(f"Open: {pages['index']}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    """End-to-end runner.

    Given a directory of Wealthsimple CSV exports, produce:
    - normalized ledger.csv
    - feedback.csv (created if missing)
    - reports (markdown + images)
    - local static site (HTML/CSS)
    and optionally open it in the default browser.
    """

    input_dir = Path(args.input_dir)
    if not input_dir.exists() or not input_dir.is_dir():
        raise SystemExit(f"Input directory not found (or not a directory): {input_dir}")

    out_root = Path(args.out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    ledger_path = out_root / "ledger.csv"
    feedback_path = out_root / "feedback.csv"
    reports_dir = out_root / "reports"
    site_dir = out_root / "site"

    # 1) Ingest
    # Wealthsimple exports are typically named like: "<Account>-monthly-statement-transactions-...csv"
    inputs = [
        str(p)
        for p in sorted(input_dir.glob("*.csv"))
        if "monthly-statement-transactions" in p.name
    ]
    if not inputs:
        raise SystemExit(
            "No Wealthsimple monthly statement transaction CSVs found in the input directory. "
            "Expected filenames containing 'monthly-statement-transactions'."
        )

    res = load_wealthsimple_csvs(inputs)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    res.ledger.to_csv(ledger_path, index=False)
    print(f"Wrote ledger: {ledger_path} ({len(res.ledger)} rows)")
    if res.warnings:
        print("\nWarnings:")
        for w in res.warnings:
            print(f" - {w}")

    # 2) Feedback loop file
    if not feedback_path.exists():
        init_feedback_file(str(feedback_path))
        print(f"Created feedback file: {feedback_path}")
    else:
        print(f"Using existing feedback file: {feedback_path}")

    # 3) Reports + graphs
    outputs = write_reports(
        _load_ledger(ledger_path),
        str(reports_dir),
        feedback_path=str(feedback_path),
        days_for_daily_brief=int(args.days),
    )
    print("\nWrote reports:")
    for k, v in outputs.items():
        print(f" - {k}: {v}")

    # 4) Local static site
    pages = build_static_site(str(reports_dir), str(site_dir), title=args.title)
    index_path = Path(pages["index"]).resolve()
    print("\nWrote UI:")
    for k, v in pages.items():
        print(f" - {k}: {v}")
    print(f"\nOpen: {index_path}")

    if args.open:
        # Use file:// URL for maximum browser compatibility.
        webbrowser.open(index_path.as_uri())
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="ops-copilot", description="Wealthsimple CSV-based Ops Copilot (MVP)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("ingest", help="Ingest one or more Wealthsimple CSV exports into a normalized ledger.csv")
    a.add_argument("--input", "-i", nargs="+", required=True, help="CSV file(s) or a directory containing CSVs")
    a.add_argument("--out", "-o", required=True, help="Output ledger path (csv)")
    a.set_defaults(func=cmd_ingest)

    r = sub.add_parser("report", help="Generate markdown reports + graphs from a normalized ledger.csv")
    r.add_argument("--ledger", "-l", required=True, help="Path to ledger.csv")
    r.add_argument("--out-dir", "-o", required=True, help="Directory for report outputs")
    r.add_argument("--feedback", "-f", default=None, help="Optional feedback.csv path (suppresses expected/false positives)")
    r.add_argument("--days", default=7, help="Window size for daily brief (default: 7)")
    r.set_defaults(func=cmd_report)

    fb = sub.add_parser("feedback-init", help="Create a feedback.csv file to drive the human-in-the-loop review loop")
    fb.add_argument("--path", "-p", required=True, help="Path to feedback.csv")
    fb.set_defaults(func=cmd_feedback_init)

    db = sub.add_parser("daily-brief", help="Generate a daily ops brief markdown for the last N days")
    db.add_argument("--ledger", "-l", required=True, help="Path to ledger.csv")
    db.add_argument("--out", "-o", required=True, help="Output path for daily_brief.md")
    db.add_argument("--feedback", "-f", default=None, help="Optional feedback.csv path")
    db.add_argument("--days", default=7, help="Window size in days (default: 7)")
    db.set_defaults(func=cmd_daily_brief)

    ui = sub.add_parser("ui", help="Build a local static HTML/CSS UI from a reports directory (no hosting required)")
    ui.add_argument("--reports-dir", "-r", required=True, help="Directory that contains markdown reports and images/")
    ui.add_argument("--out-dir", "-o", required=True, help="Output directory for the static site")
    ui.add_argument("--title", default="Wealthsimple Ops Copilot", help="Site title")
    ui.set_defaults(func=cmd_ui)

    run = sub.add_parser(
        "run",
        help="End-to-end: ingest CSVs -> create feedback.csv -> generate reports/graphs -> build local HTML UI (and open it)",
    )
    run.add_argument(
        "--input-dir",
        "-i",
        required=True,
        help="Directory containing Wealthsimple CSV monthly statement transaction exports",
    )
    run.add_argument(
        "--out-dir",
        "-o",
        default="ops_copilot_out",
        help="Output directory (default: ops_copilot_out)",
    )
    run.add_argument("--title", default="Wealthsimple Ops Copilot", help="Site title")
    run.add_argument("--days", default=7, help="Window size for daily brief (default: 7)")
    run.add_argument(
        "--no-open",
        dest="open",
        action="store_false",
        help="Do not automatically open the generated site in your browser",
    )
    run.set_defaults(open=True)
    run.set_defaults(func=cmd_run)

    args = ap.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())

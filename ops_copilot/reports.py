from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Tuple, Optional

import pandas as pd

from .anomalies import detect_anomalies, anomalies_to_frame, Anomaly
from .feedback import load_feedback, suppression_keys
from .graphs import generate_trend_graphs
from .contributions import summarize_contributions
from .risk import concentration_risk_alerts
from .brief import generate_daily_brief


def _money(x) -> str:
    try:
        return f"{float(x):,.2f}"
    except Exception:
        return str(x)


def _period(df: pd.DataFrame) -> tuple[str, str]:
    d = df.copy()
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    d = d[d["date"].notna()]
    if d.empty:
        return ("", "")
    return (str(d["date"].min().date()), str(d["date"].max().date()))


def _filter_anomalies_with_feedback(anoms: List[Anomaly], feedback_path: Optional[str | Path]) -> List[Anomaly]:
    fb = load_feedback(feedback_path)
    suppress = suppression_keys(fb)
    if not suppress:
        return anoms
    return [a for a in anoms if (str(a.event_id), str(a.kind)) not in suppress]


def generate_monthly_summary(ledger: pd.DataFrame) -> str:
    if ledger.empty:
        return "# Monthly Summary\n\nNo data.\n"

    df = ledger.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df[df["date"].notna()].copy()
    start, end = _period(df)

    lines: List[str] = []
    lines.append(f"# Monthly Summary ({start} to {end})\n\n")

    # Totals by account/category/currency
    grp = (
        df.groupby(["account", "currency", "category"], dropna=False)["amount"]
        .sum()
        .reset_index()
        .sort_values(["account", "currency", "amount"], ascending=[True, True, False])
    )

    lines.append("## Totals by account / currency / category\n\n")
    if grp.empty:
        lines.append("_No transactions._\n")
    else:
        lines.append("| Account | Currency | Category | Net amount |\n|---|---|---|---:|\n")
        for _, r in grp.iterrows():
            lines.append(f"| {r['account']} | {r['currency']} | {r['category']} | {_money(r['amount'])} |\n")

    # Contributions (feature 3)
    contrib = summarize_contributions(df)
    lines.append("\n## Contribution / deposit tracker (heuristic)\n\n")
    if contrib.by_account.empty:
        lines.append("No cash-in rows detected in this period.\n")
    else:
        lines.append("| Account | Currency | Cash-in total |\n|---|---|---:|\n")
        for _, r in contrib.by_account.iterrows():
            lines.append(f"| {r['account']} | {r['currency']} | {_money(r['contributions'])} |\n")
    if contrib.notes:
        lines.append("\n")
        for n in contrib.notes:
            lines.append(f"- {n}\n")

    # Trades overview
    trades = df[df["category"].isin(["trade_buy", "trade_sell"])].copy()
    if not trades.empty:
        lines.append("\n## Trades (human-reviewed actions)\n\n")
        t = trades.groupby(["account", "currency", "category"])["amount"].agg(["count", "sum"]).reset_index()
        lines.append("| Account | Currency | Type | Count | Gross |\n|---|---|---|---:|---:|\n")
        for _, r in t.iterrows():
            lines.append(f"| {r['account']} | {r['currency']} | {r['category']} | {int(r['count'])} | {_money(r['sum'])} |\n")

    # Dividends
    div = df[df["category"] == "income_dividend"]
    if not div.empty:
        lines.append("\n## Dividend income\n\n")
        d = div.groupby(["account", "currency"])["amount"].sum().reset_index()
        lines.append("| Account | Currency | Dividends |\n|---|---|---:|\n")
        for _, r in d.iterrows():
            lines.append(f"| {r['account']} | {r['currency']} | {_money(r['amount'])} |\n")

    return "".join(lines)


def generate_anomaly_report(ledger: pd.DataFrame, feedback_path: Optional[str | Path] = None) -> Tuple[str, pd.DataFrame]:
    raw_anoms = detect_anomalies(ledger)
    anoms = _filter_anomalies_with_feedback(raw_anoms, feedback_path)
    frame = anomalies_to_frame(anoms)

    start, end = _period(ledger)

    lines: List[str] = []
    lines.append(f"# Anomaly Report ({start} to {end})\n\n")
    lines.append("This is a *review queue*. Use `feedback.csv` to mark items as `false_positive`, `expected`, or `confirmed`.\n\n")

    if frame.empty:
        lines.append("No anomalies detected by the MVP rules (after applying feedback suppression).\n")
        return "".join(lines), frame

    counts = frame.groupby(["severity", "kind"]).size().reset_index(name="count")
    lines.append("## Summary\n\n")
    lines.append("| Severity | Kind | Count |\n|---|---|---:|\n")
    for _, r in counts.iterrows():
        lines.append(f"| {r['severity']} | {r['kind']} | {int(r['count'])} |\n")

    # Feature 5: why explanations
    lines.append("\n## Why these were flagged (reasoning)\n\n")
    lines.append("- Missing balances: reduces reliability of any downstream forecasting.\n")
    lines.append("- Unexpected currency: often indicates FX conversion or a non-default currency cash leg.\n")
    lines.append("- Amount outliers: detected using a robust baseline (median + MAD) per account/currency.\n\n")

    lines.append("## Details (first 50)\n\n")
    lines.append("| Severity | Date | Account | Kind | Event ID | Message |\n|---|---|---|---|---|---|\n")
    for _, r in frame.head(50).iterrows():
        lines.append(f"| {r['severity']} | {r['date']} | {r['account']} | {r['kind']} | {r['event_id']} | {r['message']} |\n")

    lines.append("\n### How to give feedback\n\n")
    lines.append("Append rows to `feedback.csv` with:\n")
    lines.append("- `event_id`: from the table above\n")
    lines.append("- `kind`: anomaly kind (e.g., `amount_outlier`)\n")
    lines.append("- `verdict`: `false_positive` / `expected` / `confirmed`\n")
    lines.append("- `note`: optional explanation\n")

    return "".join(lines), frame


def generate_action_pack(ledger: pd.DataFrame, feedback_path: Optional[str | Path] = None) -> str:
    """Operator checklist. AI drafts actions; human executes anything irreversible."""
    if ledger.empty:
        return "# Action Pack\n\nNo data.\n"

    df = ledger.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df[df["date"].notna()].copy()
    start, end = _period(df)

    lines: List[str] = []
    lines.append(f"# Action Pack ({start} to {end})\n\n")
    lines.append("This is a *draft* operational checklist. **Do not execute trades automatically.**\n\n")

    # 1) Trades (critical human decision)
    trades = df[df["category"].isin(["trade_buy", "trade_sell"])].copy()
    lines.append("## 1) Trades requiring human review (critical human decision)\n\n")
    lines.append("**Boundary:** trades/sells can create tax and market risk. The AI can draft memos, but you decide and execute.\n\n")
    if trades.empty:
        lines.append("No trades found in this period.\n\n")
    else:
        show = trades.sort_values("date")[["date", "account", "currency", "transaction", "symbol", "amount", "description", "event_id"]].head(30)
        lines.append("| Date | Account | Currency | Tx | Symbol | Amount | Event ID | Description |\n|---|---|---|---|---|---:|---|---|\n")
        for _, r in show.iterrows():
            sym = r["symbol"] if pd.notna(r["symbol"]) else ""
            desc = str(r["description"])[:80]
            lines.append(f"| {r['date'].date()} | {r['account']} | {r['currency']} | {r['transaction']} | {sym} | {_money(r['amount'])} | {r['event_id']} | {desc} |\n")
        lines.append("\n")

    # 2) Contributions (feature 3)
    contrib = summarize_contributions(df)
    lines.append("## 2) Contribution / deposit checklist (heuristic)\n\n")
    if contrib.by_account.empty:
        lines.append("No cash-in rows detected in this period.\n\n")
    else:
        lines.append("| Account | Currency | Cash-in total |\n|---|---|---:|\n")
        for _, r in contrib.by_account.iterrows():
            lines.append(f"| {r['account']} | {r['currency']} | {_money(r['contributions'])} |\n")
        lines.append("\n")
    for n in contrib.notes:
        lines.append(f"- {n}\n")
    if contrib.notes:
        lines.append("\n")

    # 3) Passive income
    div = df[df["category"] == "income_dividend"]
    lines.append("## 3) Passive income snapshot\n\n")
    if div.empty:
        lines.append("No dividends in this period.\n\n")
    else:
        d = div.groupby(["account", "currency"])["amount"].sum().reset_index()
        lines.append("| Account | Currency | Dividends |\n|---|---|---:|\n")
        for _, r in d.iterrows():
            lines.append(f"| {r['account']} | {r['currency']} | {_money(r['amount'])} |\n")
        lines.append("\n")

    # 4) Securities lending
    lend = df[df["category"] == "securities_lending"]
    lines.append("## 4) Securities lending / loan activity\n\n")
    if lend.empty:
        lines.append("No securities lending rows.\n\n")
    else:
        lines.append("Check whether any lending activity is expected and aligns with your preferences.\n\n")
        show = lend.sort_values("date")[["date", "account", "transaction", "symbol", "amount", "description"]].head(30)
        lines.append("| Date | Account | Tx | Symbol | Amount | Description |\n|---|---|---|---|---:|---|\n")
        for _, r in show.iterrows():
            sym = r["symbol"] if pd.notna(r["symbol"]) else ""
            lines.append(f"| {r['date'].date()} | {r['account']} | {r['transaction']} | {sym} | {_money(r['amount'])} | {str(r['description'])[:90]} |\n")
        lines.append("\n")

    # 5) Ops alerts (with feedback suppression) + risk (feature 8)
    lines.append("## 5) Ops alerts (review queue)\n\n")
    anoms = _filter_anomalies_with_feedback(detect_anomalies(df), feedback_path)
    risk_alerts = concentration_risk_alerts(df)

    if not anoms and not risk_alerts:
        lines.append("No alerts flagged.\n\n")
    else:
        if anoms:
            lines.append("### Anomalies\n\n")
            for a in anoms[:20]:
                lines.append(f"- **{a.severity.upper()}** {a.date} — {a.account}: {a.kind} — {a.message} (event_id: `{a.event_id}`)\n")
            lines.append("\n")
        if risk_alerts:
            lines.append("### Concentration risk signals (transaction-based heuristic)\n\n")
            for ra in risk_alerts:
                lines.append(f"- **{ra.severity.upper()}** {ra.kind} — {ra.message}\n")
            lines.append("\n")

    # Feature 5: "why" reasoning
    lines.append("## 6) Why these suggestions (reasoning)\n\n")
    lines.append("- This pack prioritizes *irreversible risk*: trades/sells are always human decisions.\n")
    lines.append("- Cash-in rows are treated as contribution events for registered accounts; the AI tracks the ops workflow, not CRA room.\n")
    lines.append("- Alerts are conservative and transparent; feedback lets you suppress expected patterns without hiding genuine surprises.\n\n")

    lines.append("## 7) Next steps\n\n")
    lines.append("- Spot-check 3–5 ledger rows against Wealthsimple.\n")
    lines.append("- If alerts are noisy, mark them in `feedback.csv` and rerun.\n")
    lines.append("- Add holdings snapshots later for real concentration risk (portfolio-level), not just trade activity.\n")

    return "".join(lines)


def _slug(s: str) -> str:
    return "".join([c.lower() if c.isalnum() else "-" for c in (s or "").strip()]).strip("-") or "account"


def write_reports(
    ledger: pd.DataFrame,
    out_dir: str | Path,
    feedback_path: Optional[str | Path] = None,
    days_for_daily_brief: int = 7,
) -> Dict[str, Path]:
    """
    Writes:
      - Global (all-accounts) reports into out_dir/
      - Per-account reports into out_dir/accounts/<account_slug>/
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    outputs: Dict[str, Path] = {}

    # ---------- Global (all accounts) ----------
    img_dir = out / "images"
    graphs = generate_trend_graphs(ledger, img_dir)

    monthly = generate_monthly_summary(ledger)
    monthly_path = out / "monthly_summary.md"
    monthly_path.write_text(monthly, encoding="utf-8")

    anomaly_md, anomaly_df = generate_anomaly_report(ledger, feedback_path=feedback_path)
    anomaly_path = out / "anomaly_report.md"
    anomaly_path.write_text(anomaly_md, encoding="utf-8")
    anomaly_csv = out / "anomaly_report.csv"
    anomaly_df.to_csv(anomaly_csv, index=False)

    action = generate_action_pack(ledger, feedback_path=feedback_path)
    action_path = out / "action_pack.md"
    action_path.write_text(action, encoding="utf-8")

    daily = generate_daily_brief(ledger, days=days_for_daily_brief, feedback_path=feedback_path)
    daily_path = out / "daily_brief.md"
    daily_path.write_text(daily, encoding="utf-8")

    outputs.update(
        {
            "global_daily_brief": daily_path,
            "global_monthly_summary": monthly_path,
            "global_anomaly_report_md": anomaly_path,
            "global_anomaly_report_csv": anomaly_csv,
            "global_action_pack": action_path,
        }
    )
    for k, p in graphs.items():
        outputs[f"global_graph_{k}"] = p

    # ---------- Per-account ----------
    accounts_dir = out / "accounts"
    accounts_dir.mkdir(parents=True, exist_ok=True)

    meta = {}

    if "account" in ledger.columns and not ledger.empty:
        for account in sorted([a for a in ledger["account"].dropna().unique().tolist()]):
            sub = ledger[ledger["account"] == account].copy()
            if sub.empty:
                continue

            slug = _slug(str(account))
            meta[slug] = str(account)
            a_out = accounts_dir / slug
            a_out.mkdir(parents=True, exist_ok=True)

            a_img = a_out / "images"
            a_graphs = generate_trend_graphs(sub, a_img)

            a_monthly = generate_monthly_summary(sub)
            a_monthly_path = a_out / "monthly_summary.md"
            a_monthly_path.write_text(a_monthly, encoding="utf-8")

            a_anom_md, a_anom_df = generate_anomaly_report(sub, feedback_path=feedback_path)
            a_anom_path = a_out / "anomaly_report.md"
            a_anom_path.write_text(a_anom_md, encoding="utf-8")
            a_anom_csv = a_out / "anomaly_report.csv"
            a_anom_df.to_csv(a_anom_csv, index=False)

            a_action = generate_action_pack(sub, feedback_path=feedback_path)
            a_action_path = a_out / "action_pack.md"
            a_action_path.write_text(a_action, encoding="utf-8")

            a_daily = generate_daily_brief(sub, days=days_for_daily_brief, feedback_path=feedback_path)
            a_daily_path = a_out / "daily_brief.md"
            a_daily_path.write_text(a_daily, encoding="utf-8")

            outputs.update(
                {                    f"account_{slug}_daily_brief": a_daily_path,
                    f"account_{slug}_monthly_summary": a_monthly_path,
                    f"account_{slug}_anomaly_report_md": a_anom_path,
                    f"account_{slug}_anomaly_report_csv": a_anom_csv,
                    f"account_{slug}_action_pack": a_action_path,
                }
            )
            for k, p in a_graphs.items():
                outputs[f"account_{slug}_graph_{k}"] = p

    # account metadata for UI
    if meta:
        import json
        meta_path = accounts_dir / "accounts_meta.json"
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        outputs["accounts_meta"] = meta_path

    return outputs

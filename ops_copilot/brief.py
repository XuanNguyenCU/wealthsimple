from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from .anomalies import detect_anomalies, anomalies_to_frame
from .feedback import load_feedback, suppression_keys
from .contributions import summarize_contributions
from .risk import concentration_risk_alerts


def generate_daily_brief(ledger: pd.DataFrame, days: int = 7, feedback_path: Optional[str | Path] = None) -> str:
    """
    A short operator brief for the last N days of data.
    """
    if ledger.empty:
        return "# Daily Ops Brief\n\nNo data.\n"

    df = ledger.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df[df["date"].notna()].copy()

    end = df["date"].max().normalize()
    start = end - timedelta(days=max(1, int(days)) - 1)
    window = df[(df["date"] >= start) & (df["date"] <= end)].copy()

    lines: List[str] = []
    lines.append(f"# Daily Ops Brief ({start.date()} to {end.date()})\n\n")

    # Net flows
    window["amount_num"] = pd.to_numeric(window["amount"], errors="coerce").fillna(0.0)
    net_all = float(window["amount_num"].sum())
    lines.append(f"**Net amount (all accounts):** {net_all:,.2f}\n\n")

    by_acct = window.groupby(["account","currency"])["amount_num"].sum().reset_index().sort_values(["account","currency"])
    lines.append("## Net amount by account\n\n")
    if by_acct.empty:
        lines.append("_No transactions in window._\n\n")
    else:
        lines.append("| Account | Currency | Net |\n|---|---|---:|\n")
        for _, r in by_acct.iterrows():
            lines.append(f"| {r['account']} | {r['currency']} | {float(r['amount_num']):,.2f} |\n")
        lines.append("\n")

    # Contributions tracker
    contrib = summarize_contributions(window)
    lines.append("## Contribution / deposit tracker (heuristic)\n\n")
    if contrib.by_account.empty:
        lines.append("No cash-in rows detected in this window.\n\n")
    else:
        lines.append("| Account | Currency | Cash-in total |\n|---|---|---:|\n")
        for _, r in contrib.by_account.iterrows():
            lines.append(f"| {r['account']} | {r['currency']} | {float(r['contributions']):,.2f} |\n")
        lines.append("\n")
    for n in contrib.notes:
        lines.append(f"- {n}\n")
    if contrib.notes:
        lines.append("\n")

    # Alerts
    lines.append("## Alerts\n\n")
    anoms = detect_anomalies(window)
    fb = load_feedback(feedback_path)
    suppress = suppression_keys(fb)
    anoms = [a for a in anoms if (str(a.event_id), str(a.kind)) not in suppress]

    risk_alerts = concentration_risk_alerts(window)

    if not anoms and not risk_alerts:
        lines.append("No alerts in this window.\n")
        return "".join(lines)

    if anoms:
        lines.append("### Anomalies (review queue)\n\n")
        for a in anoms[:15]:
            lines.append(f"- **{a.severity.upper()}** {a.date} — {a.account}: {a.kind} — {a.message}\n")
        lines.append("\n")

    if risk_alerts:
        lines.append("### Risk signals\n\n")
        for ra in risk_alerts:
            lines.append(f"- **{ra.severity.upper()}** {ra.kind} — {ra.message}\n")
        lines.append("\n")

    lines.append("## Human decision boundary\n\n")
    lines.append("- Do **not** auto-execute trades/sells. Use this brief to draft a decision memo, then decide and execute manually in Wealthsimple.\n")

    return "".join(lines)

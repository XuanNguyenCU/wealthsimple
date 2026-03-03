
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Dict, Optional, Tuple

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Anomaly:
    event_id: str
    date: str
    account: str
    severity: str
    kind: str
    message: str
    evidence: Dict[str, object]


def detect_anomalies(ledger: pd.DataFrame) -> List[Anomaly]:
    """
    Lightweight, transparent anomaly detection:
    - unusually large absolute amounts vs account baseline
    - negative balances (if present)
    - unexpected currency usage per account
    - missing balance values
    """
    anomalies: List[Anomaly] = []
    if ledger.empty:
        return anomalies

    df = ledger.copy()

    # Ensure numeric
    df["amount_num"] = pd.to_numeric(df["amount"], errors="coerce")
    df["balance_num"] = pd.to_numeric(df["balance"], errors="coerce")

    # Missing balances (not necessarily wrong, but operationally relevant)
    miss_bal = df["balance_num"].isna()
    for _, r in df[miss_bal].head(50).iterrows():
        anomalies.append(Anomaly(
            event_id=str(r["event_id"]),
            date=str(r["date"].date()),
            account=str(r["account"]),
            severity="low",
            kind="missing_balance",
            message="Missing balance value in statement row.",
            evidence={"transaction": r["transaction"], "amount": r["amount"], "currency": r["currency"]}
        ))

    # Negative balance
    neg_bal = df["balance_num"].notna() & (df["balance_num"] < -1e-6)
    for _, r in df[neg_bal].iterrows():
        anomalies.append(Anomaly(
            event_id=str(r["event_id"]),
            date=str(r["date"].date()),
            account=str(r["account"]),
            severity="high",
            kind="negative_balance",
            message="Balance is negative; verify statement correctness or pending settlement effects.",
            evidence={"balance": float(r["balance_num"]), "currency": r["currency"], "transaction": r["transaction"]}
        ))

    # Unexpected currency per account (mode currency is expected)
    for acct, g in df.groupby("account"):
        cur_counts = g["currency"].value_counts(dropna=False)
        if cur_counts.empty:
            continue
        expected = cur_counts.index[0]
        unexpected = g[g["currency"] != expected]
        for _, r in unexpected.iterrows():
            anomalies.append(Anomaly(
                event_id=str(r["event_id"]),
                date=str(r["date"].date()),
                account=str(r["account"]),
                severity="medium",
                kind="unexpected_currency",
                message=f"Currency differs from the most common currency for this account (expected {expected}).",
                evidence={"currency": r["currency"], "expected": expected, "amount": r["amount"], "transaction": r["transaction"]}
            ))

    # Large amount outliers within each (account, currency, category)
    # Use robust scale: median + MAD
    for (acct, cur), g in df.groupby(["account", "currency"]):
        amt = g["amount_num"].dropna()
        if len(amt) < 8:
            continue
        med = float(np.median(np.abs(amt)))
        mad = float(np.median(np.abs(np.abs(amt) - med))) + 1e-9
        # 8 MAD is conservative
        threshold = med + 8.0 * mad
        out = g[g["amount_num"].abs() > threshold]
        for _, r in out.iterrows():
            anomalies.append(Anomaly(
                event_id=str(r["event_id"]),
                date=str(r["date"].date()),
                account=str(r["account"]),
                severity="medium",
                kind="amount_outlier",
                message="Amount is unusually large relative to this account/currency baseline; sanity-check intent.",
                evidence={"amount": float(r["amount_num"]), "threshold": threshold, "currency": r["currency"], "category": r["category"], "transaction": r["transaction"]}
            ))

    # Deterministic ordering for report output
    sev_rank = {"high": 0, "medium": 1, "low": 2}
    anomalies.sort(key=lambda a: (sev_rank.get(a.severity, 9), a.account, a.date, a.kind))
    return anomalies


def anomalies_to_frame(anoms: List[Anomaly]) -> pd.DataFrame:
    if not anoms:
        return pd.DataFrame(columns=["severity", "kind", "date", "account", "message", "event_id", "evidence"])
    return pd.DataFrame([{
        "severity": a.severity,
        "kind": a.kind,
        "date": a.date,
        "account": a.account,
        "message": a.message,
        "event_id": a.event_id,
        "evidence": a.evidence,
    } for a in anoms])

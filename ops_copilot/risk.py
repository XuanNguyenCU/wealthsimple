from __future__ import annotations

from dataclasses import dataclass
from typing import List, Dict, Tuple

import pandas as pd


@dataclass(frozen=True)
class RiskAlert:
    severity: str
    kind: str
    message: str
    evidence: Dict[str, object]


def concentration_risk_alerts(ledger: pd.DataFrame, top_symbol_share_threshold: float = 0.35, top3_share_threshold: float = 0.70) -> List[RiskAlert]:
    """
    Transaction-based concentration heuristic (since MVP doesn't ingest holdings snapshots):
    - Uses absolute trade notional by symbol from BUY/SELL rows
    - Flags if a single symbol dominates traded notional in the period.
    Limitations: this is not portfolio concentration; it's activity concentration.
    """
    alerts: List[RiskAlert] = []
    if ledger.empty:
        return alerts

    df = ledger.copy()
    df["amount_num"] = pd.to_numeric(df["amount"], errors="coerce").abs()
    trades = df[df["category"].isin(["trade_buy","trade_sell"])].copy()
    trades = trades[trades["symbol"].notna() & (trades["symbol"].astype(str).str.strip() != "")]

    if trades.empty:
        return alerts

    by_sym = trades.groupby("symbol")["amount_num"].sum().sort_values(ascending=False)
    total = float(by_sym.sum())
    if total <= 0:
        return alerts

    shares = (by_sym / total).to_dict()
    top1_sym = by_sym.index[0]
    top1_share = float(shares[top1_sym])

    if top1_share >= top_symbol_share_threshold:
        alerts.append(RiskAlert(
            severity="medium" if top1_share < 0.5 else "high",
            kind="activity_concentration",
            message=f"Trading activity is concentrated in {top1_sym} ({top1_share:.0%} of traded notional in this period). Consider whether sizing aligns with your risk intent.",
            evidence={"top_symbol": top1_sym, "top_share": top1_share, "total_traded_notional": total}
        ))

    top3 = by_sym.head(3)
    top3_share = float(top3.sum() / total)
    if len(top3) >= 3 and top3_share >= top3_share_threshold:
        alerts.append(RiskAlert(
            severity="medium",
            kind="top3_activity_concentration",
            message=f"Top 3 symbols account for {top3_share:.0%} of traded notional. If this is unintentional, consider diversifying execution cadence.",
            evidence={"top3": list(top3.index), "top3_share": top3_share, "total_traded_notional": total}
        ))

    return alerts

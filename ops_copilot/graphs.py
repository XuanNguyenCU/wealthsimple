from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
import matplotlib.pyplot as plt


def _ensure_dt(ledger: pd.DataFrame) -> pd.DataFrame:
    df = ledger.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df[df["date"].notna()].copy()
    return df


def generate_trend_graphs(ledger: pd.DataFrame, out_dir: str | Path) -> Dict[str, Path]:
    """
    Creates simple, interpretable time-series plots:
      1) Net amount per day (all accounts)
      2) Cumulative net amount per account
      3) Cashflow by account (daily)
    Returns a dict of image keys -> paths.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    df = _ensure_dt(ledger)
    if df.empty:
        return {}

    df["amount_num"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0.0)

    images: Dict[str, Path] = {}

    # 1) Net amount per day (all accounts)
    daily = df.groupby(df["date"].dt.date)["amount_num"].sum().reset_index(name="net")
    fig = plt.figure()
    plt.plot(pd.to_datetime(daily["date"]), daily["net"])
    plt.xlabel("Date")
    plt.ylabel("Net amount")
    plt.title("Net amount per day (all accounts)")
    fig.autofmt_xdate()
    p = out / "net_amount_per_day.png"
    plt.savefig(p, bbox_inches="tight", dpi=140)
    plt.close(fig)
    images["net_amount_per_day"] = p

    # 2) Cumulative net per account
    acct_daily = df.groupby([df["date"].dt.date, "account"])["amount_num"].sum().reset_index()
    acct_daily["date"] = pd.to_datetime(acct_daily["date"])
    fig = plt.figure()
    for acct, g in acct_daily.sort_values("date").groupby("account"):
        g = g.sort_values("date")
        plt.plot(g["date"], g["amount_num"].cumsum(), label=acct)
    plt.xlabel("Date")
    plt.ylabel("Cumulative net amount")
    plt.title("Cumulative net amount by account")
    plt.legend(fontsize=8)
    fig.autofmt_xdate()
    p = out / "cumulative_net_by_account.png"
    plt.savefig(p, bbox_inches="tight", dpi=140)
    plt.close(fig)
    images["cumulative_net_by_account"] = p

    # 3) Daily cashflow by account (not cumulative)
    fig = plt.figure()
    for acct, g in acct_daily.sort_values("date").groupby("account"):
        g = g.sort_values("date")
        plt.plot(g["date"], g["amount_num"], label=acct)
    plt.xlabel("Date")
    plt.ylabel("Net amount (daily)")
    plt.title("Daily net amount by account")
    plt.legend(fontsize=8)
    fig.autofmt_xdate()
    p = out / "daily_net_by_account.png"
    plt.savefig(p, bbox_inches="tight", dpi=140)
    plt.close(fig)
    images["daily_net_by_account"] = p

    return images

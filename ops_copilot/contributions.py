from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

import pandas as pd


REGISTERED_ACCOUNTS = {"TFSA", "FHSA", "RRSP"}


@dataclass(frozen=True)
class ContributionSummary:
    by_account: pd.DataFrame  # columns: account, currency, contributions
    notes: List[str]


def summarize_contributions(ledger: pd.DataFrame) -> ContributionSummary:
    """
    Heuristic: treat category == cash_in as a contribution/deposit event.
    For TFSA/FHSA, this approximates contributions.
    """
    notes: List[str] = []
    if ledger.empty:
        return ContributionSummary(by_account=pd.DataFrame(columns=["account", "currency", "contributions"]), notes=notes)

    df = ledger.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df[df["date"].notna()].copy()
    df["amount_num"] = pd.to_numeric(df["amount"], errors="coerce")

    cash_in = df[df["category"] == "cash_in"].copy()
    if cash_in.empty:
        return ContributionSummary(by_account=pd.DataFrame(columns=["account", "currency", "contributions"]), notes=notes)

    grp = cash_in.groupby(["account", "currency"])["amount_num"].sum().reset_index()
    grp = grp.rename(columns={"amount_num": "contributions"})
    # add notes for registered accounts
    reg = grp[grp["account"].isin(REGISTERED_ACCOUNTS)]
    if not reg.empty:
        notes.append("Registered accounts (TFSA/FHSA) shown here are *heuristic contributions* based on cash-in rows in the statement export.")
        notes.append("This MVP does not know CRA room; treat as an ops tracker, not a compliance source of truth.")
    return ContributionSummary(by_account=grp.sort_values(["account","currency"]), notes=notes)

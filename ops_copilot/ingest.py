
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional, Tuple, List, Dict

import pandas as pd
from pandas.errors import EmptyDataError


DEFAULT_COLUMNS = ["date", "transaction", "description", "amount", "balance", "currency"]


@dataclass(frozen=True)
class IngestResult:
    ledger: pd.DataFrame
    warnings: List[str]


def _infer_account_name(path: Path) -> str:
    # Examples:
    # TFSA-monthly-statement-transactions-....csv
    # Non-registered-monthly-statement-transactions-....csv
    # Chequing-monthly-statement-transactions-....csv
    stem = path.name
    return stem.split("-monthly-statement-transactions-")[0].strip()


def _clean_df(df: pd.DataFrame) -> pd.DataFrame:
    # Standardize headers: strip, lower
    df = df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    # Keep only expected columns if they exist; otherwise keep all
    missing = [c for c in DEFAULT_COLUMNS if c not in df.columns]
    if missing:
        # allow partial; will fail later with clear error
        pass
    # Drop fully empty rows and rows with no transaction/date
    df = df.dropna(how="all")
    # Some statements include blank spacer rows where all fields are NaN
    if "transaction" in df.columns:
        df = df[df["transaction"].notna()]
    if "date" in df.columns:
        df = df[df["date"].notna()]
    return df


def _parse_amount(x) -> Optional[float]:
    if pd.isna(x):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip()
    if not s:
        return None
    # Remove currency symbols/commas
    s = s.replace(",", "")
    s = re.sub(r"[^0-9\.\-\+]", "", s)
    try:
        return float(s)
    except ValueError:
        return None


def _parse_date(x) -> Optional[pd.Timestamp]:
    if pd.isna(x):
        return None
    try:
        return pd.to_datetime(x, errors="coerce").normalize()
    except Exception:
        return None


def _parse_tx_code(tx: str) -> str:
    # Wealthsimple uses codes like DIV, BUY, SELL, LOAN, REFER, etc.
    tx = (tx or "").strip()
    if not tx:
        return "UNKNOWN"
    return tx.split()[0].upper()


def _extract_symbol_from_description(desc: str) -> Optional[str]:
    # Common pattern: "NVDA - NVIDIA Corp: ..."
    if not desc or pd.isna(desc):
        return None
    m = re.match(r"\s*([A-Z0-9\.\-]{1,10})\s*-\s*", str(desc).strip())
    if m:
        return m.group(1)
    return None


def _categorize(tx_code: str, desc: str) -> Tuple[str, str]:
    tx_code = (tx_code or "UNKNOWN").upper()
    d = (desc or "").lower()

    if tx_code == "DIV":
        return "income_dividend", "Dividend distribution"
    if tx_code in {"BUY"}:
        return "trade_buy", "Buy order executed"
    if tx_code in {"SELL"}:
        return "trade_sell", "Sell order executed"
    if tx_code in {"DEP", "DEPOSIT"}:
        return "cash_in", "Deposit / contribution"
    if tx_code in {"WD", "WITHDRAWAL"}:
        return "cash_out", "Withdrawal"
    if tx_code in {"FEE"} or "fee" in d:
        return "fee", "Fee charged"
    if tx_code in {"INT"} or "interest" in d:
        return "interest", "Interest"
    if tx_code in {"LOAN"} or "loan" in d:
        return "securities_lending", "Securities lending / loan activity"
    if tx_code in {"REFER"} or "referral" in d:
        return "bonus", "Referral / bonus"
    if "fx rate" in d or "fx" in d:
        return "fx", "Foreign exchange related"
    return "other", "Unclassified / other"


def load_wealthsimple_csvs(paths: Iterable[str | Path]) -> IngestResult:
    warnings: List[str] = []
    frames: List[pd.DataFrame] = []

    for p in paths:
        path = Path(p)
        if not path.exists():
            warnings.append(f"Missing file: {path}")
            continue

        # Robust read: skip empty or malformed exports (e.g., months with no activity, or failed downloads saved as .csv)
        if path.stat().st_size == 0:
            warnings.append(f"Skipped empty file: {path}")
            continue
        try:
            df = pd.read_csv(path, encoding="utf-8-sig")
        except EmptyDataError:
            warnings.append(f"Skipped unreadable/empty CSV (no columns): {path}")
            continue
        except Exception as e:
            warnings.append(f"Skipped CSV due to read error: {path} ({type(e).__name__}: {e})")
            continue
        df = _clean_df(df)

        # Validate columns
        cols = set(df.columns)
        required = {"date", "transaction", "description", "amount", "balance", "currency"}
        if not required.issubset(cols):
            missing = sorted(list(required - cols))
            raise ValueError(f"{path.name}: missing required columns {missing}. Found: {sorted(list(cols))}")

        account = _infer_account_name(path)
        df["account"] = account

        # Parse & normalize
        df["date"] = df["date"].apply(_parse_date)
        df["amount"] = df["amount"].apply(_parse_amount)
        df["balance"] = df["balance"].apply(_parse_amount)
        df["currency"] = df["currency"].astype(str).str.strip().str.upper()

        df["tx_code"] = df["transaction"].astype(str).apply(_parse_tx_code)
        df["symbol"] = df["description"].astype(str).apply(_extract_symbol_from_description)

        cats = df.apply(lambda r: _categorize(str(r["tx_code"]), str(r["description"])), axis=1, result_type="expand")
        cats.columns = ["category", "category_reason"]
        df = pd.concat([df, cats], axis=1)

        # Quality warnings
        bad_dates = int(df["date"].isna().sum())
        bad_amts = int(df["amount"].isna().sum())
        if bad_dates:
            warnings.append(f"{path.name}: {bad_dates} rows have unparseable dates (dropped).")
        if bad_amts:
            warnings.append(f"{path.name}: {bad_amts} rows have unparseable amounts (kept as null).")

        df = df[df["date"].notna()].copy()

        # Deterministic ordering
        df = df.sort_values(["date", "account", "currency", "amount"], kind="mergesort")

        # Add stable id for auditability (hash of key fields)
        df["event_id"] = pd.util.hash_pandas_object(
            df[["date", "account", "transaction", "description", "amount", "balance", "currency"]].fillna(""),
            index=False
        ).astype("uint64").astype(str)

        frames.append(df)

    if not frames:
        raise ValueError("No valid CSVs loaded.")

    ledger = pd.concat(frames, ignore_index=True)

    # Standard column order
    ordered = [
        "event_id", "date", "account", "transaction", "tx_code", "category", "category_reason",
        "symbol", "description", "amount", "balance", "currency"
    ]
    for c in ordered:
        if c not in ledger.columns:
            ledger[c] = None
    ledger = ledger[ordered].sort_values(["date", "account"], kind="mergesort").reset_index(drop=True)

    return IngestResult(ledger=ledger, warnings=warnings)

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Set, Tuple

import pandas as pd


FEEDBACK_COLUMNS = ["event_id", "kind", "verdict", "note", "timestamp"]


def init_feedback_file(path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        df = pd.DataFrame(columns=FEEDBACK_COLUMNS)
        df.to_csv(p, index=False)
    return p


def load_feedback(path: Optional[str | Path]) -> pd.DataFrame:
    if not path:
        return pd.DataFrame(columns=FEEDBACK_COLUMNS)
    p = Path(path)
    if not p.exists():
        return pd.DataFrame(columns=FEEDBACK_COLUMNS)
    df = pd.read_csv(p)
    # normalize columns
    df.columns = [str(c).strip().lower() for c in df.columns]
    for c in FEEDBACK_COLUMNS:
        if c not in df.columns:
            df[c] = None
    df = df[FEEDBACK_COLUMNS].copy()
    return df


def suppression_keys(feedback: pd.DataFrame) -> Set[Tuple[str, str]]:
    """
    Returns a set of (event_id, kind) that should be suppressed from anomaly output
    based on user feedback.
    Verdict values supported:
      - false_positive (suppress)
      - expected (suppress)
      - confirmed (keep)
    """
    if feedback is None or feedback.empty:
        return set()
    f = feedback.copy()
    f["verdict"] = f["verdict"].astype(str).str.strip().str.lower()
    suppress = f[f["verdict"].isin(["false_positive", "expected"])].copy()
    suppress["event_id"] = suppress["event_id"].astype(str)
    suppress["kind"] = suppress["kind"].astype(str)
    return set(zip(suppress["event_id"], suppress["kind"]))

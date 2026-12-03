"""Confidence normalisation, filtering and intensity flagging."""
from __future__ import annotations

import pandas as pd

from config import settings as cfg
from modules.risk_engine import detect_hotspot_anomalies

_ORDER = {"Low": 0, "Nominal": 1, "High": 2}


def normalize_confidence(value) -> str:
    s = str(value).strip().lower()
    if s in ("h", "high"):
        return "High"
    if s in ("n", "nominal"):
        return "Nominal"
    if s in ("l", "low"):
        return "Low"
    try:  # MODIS numeric percentage
        pct = float(s)
        return "High" if pct >= 80 else "Nominal" if pct >= 30 else "Low"
    except ValueError:
        return "Nominal"


def process_hotspots(raw: pd.DataFrame, min_confidence: str = "All") -> pd.DataFrame:
    if raw is None or raw.empty:
        return pd.DataFrame(columns=["hotspot_id", "latitude", "longitude", "brightness", "frp",
                                     "confidence_label", "intensity_flag", "observation_timestamp",
                                     "data_source_type"])
    df = raw.copy()
    df["confidence_label"] = df["confidence"].map(normalize_confidence)
    if min_confidence == "High Only":
        df = df[df["confidence_label"] == "High"]
    elif min_confidence == "Nominal & High":
        df = df[df["confidence_label"].isin(["Nominal", "High"])]
    df = df.sort_values("frp", ascending=False).reset_index(drop=True)
    if df.empty:
        return df
    anomalous = detect_hotspot_anomalies(df)
    df["intensity_flag"] = "Normal"
    df.loc[df["frp"] >= cfg.HIGH_FRP_MW, "intensity_flag"] = "Elevated"
    df.loc[anomalous.values, "intensity_flag"] = "Anomalous High-Intensity"
    df["hotspot_id"] = [f"HS-{i + 1:03d}" for i in range(len(df))]
    return df

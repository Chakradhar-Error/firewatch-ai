"""Explainable risk scoring, spread heuristic, and IsolationForest anomaly detection."""
from __future__ import annotations

import numpy as np
import pandas as pd

from config import settings as cfg

COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def _clip01(x: float) -> float:
    return float(min(1.0, max(0.0, x)))


def degrees_to_cardinal(deg: float) -> str:
    return COMPASS[int((float(deg) % 360) / 45.0 + 0.5) % 8]


def downwind_cardinal(wind_from_deg: float) -> str:
    """Meteorological wind direction is where wind blows FROM; fire moves TO the opposite."""
    ix = int((float(wind_from_deg) % 360) / 45.0 + 0.5) % 8
    return COMPASS[(ix + 4) % 8]


def categorize_risk(score: float) -> tuple[str, str]:
    for upper, label, color in cfg.RISK_CATEGORIES:
        if score < upper:
            return label, color
    return cfg.RISK_CATEGORIES[-1][1], cfg.RISK_CATEGORIES[-1][2]


def calculate_wildfire_risk(temp_c, humidity_pct, wind_kmh, rainfall_mm, ndvi_dryness, slope_deg) -> dict:
    sub = {
        "Temperature": _clip01((temp_c - 15.0) / 30.0),
        "Low Humidity": _clip01((85.0 - humidity_pct) / 75.0),
        "Wind Speed": _clip01(wind_kmh / 50.0),
        "Rainfall Deficit": _clip01((15.0 - rainfall_mm) / 15.0),
        "Vegetation Dryness": _clip01(ndvi_dryness),
    }
    base_pts = {k: sub[k] * cfg.RISK_WEIGHTS[k] * 100.0 for k in sub}
    base = sum(base_pts.values())
    slope_factor = 1.0 + _clip01(slope_deg / cfg.SLOPE_SATURATION_DEG) * cfg.SLOPE_MAX_AMPLIFICATION
    raw = base * slope_factor
    score = min(100.0, raw)  # explicit clip: slope amplification can never exceed 100
    contributions = {k: round(v, 1) for k, v in base_pts.items()}
    contributions["Terrain Slope Amplification"] = round(score - base, 1) if raw <= 100 else round(100.0 - base, 1)
    label, color = categorize_risk(score)
    drivers = [k for k, v in sorted(base_pts.items(), key=lambda kv: kv[1], reverse=True)
               if v >= 0.5 * cfg.RISK_WEIGHTS[k] * 100.0][:3]
    return {
        "score": round(score, 1),
        "category": label,
        "color": color,
        "contributions": contributions,
        "top_drivers": drivers,
        "slope_factor": round(slope_factor, 3),
    }


def evaluate_spread_risk(wind_kmh, wind_dir_deg, humidity_pct, slope_deg) -> dict:
    index = wind_kmh * 1.4 + max(0.0, (50.0 - humidity_pct) * 0.6) + slope_deg * 0.5
    label = next(lbl for upper, lbl in cfg.SPREAD_CATEGORIES if index < upper)
    return {
        "spread_index": round(index, 1),
        "spread_category": label,
        "wind_from": degrees_to_cardinal(wind_dir_deg),
        "predominant_spread_direction": downwind_cardinal(wind_dir_deg),
        "downwind_bearing_deg": (float(wind_dir_deg) + 180.0) % 360.0,
        "disclaimer": ("Meteorological directional heuristic — not a Rothermel/FARSITE physical "
                       "fire-behaviour simulation."),
    }


def detect_hotspot_anomalies(df: pd.DataFrame) -> pd.Series:
    """Boolean Series: True = anomalous high-intensity (IsolationForest, FRP-threshold fallback)."""
    if df.empty:
        return pd.Series(dtype=bool)
    fallback = (df["frp"] >= cfg.FRP_FALLBACK_MW)
    if len(df) < cfg.ISO_MIN_POINTS:
        return fallback
    try:
        from sklearn.ensemble import IsolationForest
        X = df[["frp", "brightness"]].astype(float).values
        model = IsolationForest(contamination=cfg.ISO_CONTAMINATION, random_state=42)
        outlier = model.fit_predict(X) == -1
        # Only the HIGH-intensity side counts as a fire anomaly (not unusually weak points).
        high_side = df["frp"].values >= np.median(df["frp"].values)
        return pd.Series(outlier & high_side, index=df.index)
    except Exception:  # noqa: BLE001  (blocked DLLs, etc.)
        return fallback

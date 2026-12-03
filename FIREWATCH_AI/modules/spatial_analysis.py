"""Haversine proximity triage into P1-P4 evacuation priority tiers."""
from __future__ import annotations

import numpy as np
import pandas as pd

from config import settings as cfg

EARTH_R_KM = 6371.0

TIERS = {
    "P1": ("CRITICAL", "P1 - Immediate Evacuation Readiness"),
    "P2": ("HIGH", "P2 - High Alert / Vulnerable Group Pre-Evacuation"),
    "P3": ("MODERATE", "P3 - Active Monitoring & Community Advisory"),
    "P4": ("LOW", "P4 - Routine Watch"),
}

OUT_COLS = ["Asset Name", "Type", "Population / Capacity", "Nearest Hotspot", "Distance (km)",
            "Nearest FRP (MW)", "Tier", "Status", "Evacuation Priority", "latitude", "longitude"]


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_R_KM * np.arcsin(np.sqrt(a))


def tier_for_distance(dist_km: float, risk_score: float) -> str:
    p1 = cfg.P1_KM_SEVERE if risk_score >= cfg.P1_SEVERE_SCORE else cfg.P1_KM
    p2 = cfg.P2_KM_SEVERE if risk_score >= cfg.P2_SEVERE_SCORE else cfg.P2_KM
    if dist_km <= p1:
        return "P1"
    if dist_km <= p2:
        return "P2"
    if dist_km <= cfg.P3_KM:
        return "P3"
    return "P4"


def assess_threatened_areas(hotspots_df: pd.DataFrame, settlements_df: pd.DataFrame,
                            regional_risk_score: float, spread_direction: str | None = None) -> pd.DataFrame:
    if settlements_df is None or settlements_df.empty:
        return pd.DataFrame(columns=OUT_COLS)
    rows = []
    has_hs = hotspots_df is not None and not hotspots_df.empty
    if has_hs:
        hlat = hotspots_df["latitude"].to_numpy(float)
        hlon = hotspots_df["longitude"].to_numpy(float)
    for _, s in settlements_df.iterrows():
        if has_hs:
            d = haversine_km(s["latitude"], s["longitude"], hlat, hlon)
            i = int(np.argmin(d))
            dist = float(d[i])
            tier = tier_for_distance(dist, regional_risk_score)
            nearest, frp = hotspots_df.iloc[i]["hotspot_id"], float(hotspots_df.iloc[i]["frp"])
        else:
            dist, tier, nearest, frp = float("nan"), "P4", "—", 0.0
        status, label = TIERS[tier]
        rows.append({
            "Asset Name": s["asset_name"], "Type": s["asset_type"],
            "Population / Capacity": s.get("population_or_capacity", "n/a"),
            "Nearest Hotspot": nearest, "Distance (km)": round(dist, 2) if has_hs else None,
            "Nearest FRP (MW)": round(frp, 1), "Tier": tier, "Status": status,
            "Evacuation Priority": label, "latitude": float(s["latitude"]), "longitude": float(s["longitude"]),
        })
    out = pd.DataFrame(rows, columns=OUT_COLS)
    return out.sort_values(["Tier", "Distance (km)"], na_position="last").reset_index(drop=True)

"""Deterministic, evidence-linked emergency recommendations."""
from __future__ import annotations

from config import settings as cfg


def generate_actionable_recommendations(risk_result, spread_result, weather, threatened_df, hotspots_df) -> list[dict]:
    recs: list[dict] = []
    score = risk_result["score"]
    wind = weather["wind_speed_kmh"]
    hum = weather["humidity_pct"]
    rain = weather["rainfall_24h_mm"]
    spread_dir = spread_result["predominant_spread_direction"]
    p1_km = cfg.P1_KM_SEVERE if score >= cfg.P1_SEVERE_SCORE else cfg.P1_KM

    if threatened_df is not None and not threatened_df.empty:
        for _, r in threatened_df[threatened_df["Tier"] == "P1"].iterrows():
            recs.append({
                "priority": "IMMEDIATE 0-2 Hours", "category": "Evacuation Readiness",
                "action": f"Activate evacuation staging for {r['Asset Name']} ({r['Type']}, {r['Population / Capacity']}).",
                "trigger": f"Active hotspot {r['Nearest Hotspot']} detected {r['Distance (km)']} km away "
                           f"[threshold ≤ {p1_km} km at risk score {score}].",
            })
        for _, r in threatened_df[threatened_df["Tier"] == "P2"].iterrows():
            recs.append({
                "priority": "URGENT 2-6 Hours", "category": "Pre-Evacuation",
                "action": f"Pre-alert vulnerable groups and pre-position transport near {r['Asset Name']} ({r['Type']}).",
                "trigger": f"Hotspot {r['Nearest Hotspot']} is {r['Distance (km)']} km away "
                           f"[P2 band ≤ {cfg.P2_KM_SEVERE if score >= cfg.P2_SEVERE_SCORE else cfg.P2_KM} km].",
            })

    if hotspots_df is not None and not hotspots_df.empty:
        anom = hotspots_df[hotspots_df["intensity_flag"] == "Anomalous High-Intensity"]
        for _, h in anom.head(3).iterrows():
            recs.append({
                "priority": "IMMEDIATE 0-2 Hours", "category": "Verification",
                "action": f"Dispatch UAV / ground crew to verify {h['hotspot_id']} ({h['latitude']:.3f}, {h['longitude']:.3f}).",
                "trigger": f"IsolationForest flagged FRP {h['frp']:.1f} MW / brightness {h['brightness']:.0f} K as an "
                           f"anomalous high-intensity outlier.",
            })

    if wind >= 20:
        recs.append({
            "priority": "URGENT 2-6 Hours", "category": "Suppression Positioning",
            "action": f"Position water tenders and firebreak crews on the {spread_dir} flank (downwind).",
            "trigger": f"Wind {wind:.0f} km/h from {spread_result['wind_from']} [threshold ≥ 20 km/h]; "
                       f"spread index {spread_result['spread_index']} ({spread_result['spread_category']}).",
        })
    if hum <= 30 or rain < 2:
        recs.append({
            "priority": "OPERATIONAL 6-24 Hours", "category": "Fuel Dryness Control",
            "action": "Restrict burning and forest entry; pre-wet high-value fuel breaks near settlements.",
            "trigger": f"Humidity {hum:.0f}% [≤ 30%] / 24 h rainfall {rain:.1f} mm [< 2 mm].",
        })
    if score >= 65:
        recs.append({
            "priority": "OPERATIONAL 6-24 Hours", "category": "Readiness",
            "action": "Raise district control room to enhanced alert and request mutual-aid fire resources.",
            "trigger": f"Composite risk score {score} ({risk_result['category']}) [threshold ≥ 65].",
        })
    if not recs:
        recs.append({
            "priority": "OPERATIONAL 6-24 Hours", "category": "Routine Watch",
            "action": "Maintain routine satellite and weather monitoring; no escalation required.",
            "trigger": f"No settlement within triage range and risk score {score} below escalation thresholds.",
        })
    order = {"IMMEDIATE": 0, "URGENT": 1, "OPERATIONAL": 2}
    return sorted(recs, key=lambda r: order[r["priority"].split()[0]])

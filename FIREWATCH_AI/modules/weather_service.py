"""Open-Meteo live weather with offline fallback to nearest station record."""
from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pandas as pd
import requests

from config import settings as cfg


def _nearest_station(lat: float, lon: float, df: pd.DataFrame) -> pd.Series:
    d = np.hypot(df["latitude"] - lat, (df["longitude"] - lon) * np.cos(np.radians(lat)))
    return df.iloc[int(d.values.argmin())]


def _offline(lat: float, lon: float, fallback_df: pd.DataFrame, reason: str) -> dict:
    row = _nearest_station(lat, lon, fallback_df)
    return {
        "temperature_c": float(row["temperature_c"]),
        "humidity_pct": float(row["humidity_pct"]),
        "wind_speed_kmh": float(row["wind_speed_kmh"]),
        "wind_direction_deg": float(row["wind_direction_deg"]),
        "rainfall_24h_mm": float(row["rainfall_24h_mm"]),
        "timestamp": str(row["observation_time"]),
        "source": f"OFFLINE FALLBACK — simulated station '{row['station_name']}' ({reason})",
        "is_live": False,
    }


def fetch_open_meteo_weather(lat: float, lon: float, fallback_df: pd.DataFrame) -> dict:
    params = {
        "latitude": round(float(lat), 4),
        "longitude": round(float(lon), 4),
        "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,wind_direction_10m",
        "hourly": "precipitation",
        "past_days": 1,
        "forecast_days": 1,
        "wind_speed_unit": "kmh",
        "timezone": "UTC",
    }
    try:
        r = requests.get(cfg.OPEN_METEO_URL, params=params, timeout=cfg.HTTP_TIMEOUT_S)
        r.raise_for_status()
        js = r.json()
        cur = js["current"]
        # 24 h rainfall = sum of hourly precipitation up to the current hour.
        times = js.get("hourly", {}).get("time", [])
        precip = js.get("hourly", {}).get("precipitation", [])
        rain24 = 0.0
        if times and precip:
            now = cur.get("time", "")
            idx = [i for i, t in enumerate(times) if t <= now]
            last = idx[-1] if idx else len(times) - 1
            window = precip[max(0, last - 23): last + 1]
            rain24 = float(sum(v for v in window if v is not None))
        return {
            "temperature_c": float(cur["temperature_2m"]),
            "humidity_pct": float(cur["relative_humidity_2m"]),
            "wind_speed_kmh": float(cur["wind_speed_10m"]),
            "wind_direction_deg": float(cur["wind_direction_10m"]),
            "rainfall_24h_mm": round(rain24, 1),
            "timestamp": f"{cur.get('time', datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M'))} UTC",
            "source": f"LIVE Open-Meteo forecast API at {lat:.3f}, {lon:.3f}",
            "is_live": True,
        }
    except (requests.RequestException, KeyError, ValueError, TypeError) as exc:
        return _offline(lat, lon, fallback_df, f"Open-Meteo unreachable: {type(exc).__name__}")

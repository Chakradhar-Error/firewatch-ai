"""Central configuration for FIREWATCH AI. No secrets are hardcoded."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = DATA_DIR / "cache"

# --- Secrets (environment only) -------------------------------------------
NASA_FIRMS_MAP_KEY = os.environ.get("NASA_FIRMS_MAP_KEY", "").strip()

# --- Endpoints --------------------------------------------------------------
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
FIRMS_AREA_URL = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"
FIRMS_SOURCES = {
    "VIIRS S-NPP (375 m)": "VIIRS_SNPP_NRT",
    "VIIRS NOAA-20 (375 m)": "VIIRS_NOAA20_NRT",
    "VIIRS NOAA-21 (375 m)": "VIIRS_NOAA21_NRT",
    "MODIS (1 km)": "MODIS_NRT",
}
HTTP_TIMEOUT_S = 20

# --- Data files ---------------------------------------------------------------
DEMO_HOTSPOTS_CSV = DATA_DIR / "demo_fire_hotspots.csv"
DEMO_WEATHER_CSV = DATA_DIR / "demo_weather_observations.csv"
DEMO_SETTLEMENTS_CSV = DATA_DIR / "demo_settlements_infrastructure.csv"
# Drop a real FIRMS CSV (downloaded from the FIRMS portal) here to use as backup.
BACKUP_REAL_FIRMS_CSV = DATA_DIR / "backup_real_firms.csv"
LIVE_CACHE_CSV = CACHE_DIR / "last_live_firms.csv"
LIVE_CACHE_META = CACHE_DIR / "last_live_firms.json"

# --- Demo region (Eastern Ghats / Bhadrachalam-Kothagudem forest belt) -----
DEFAULT_REGION = {
    "name": "Eastern Ghats / Bhadrachalam-Kothagudem Forest Belt",
    "center_lat": 17.70,
    "center_lon": 80.90,
    "zoom": 11,
    "bbox": "78.0,16.0,83.0,20.0",
}

# --- Risk model -----------------------------------------------------------------
RISK_WEIGHTS = {
    "Temperature": 0.25,
    "Low Humidity": 0.25,
    "Wind Speed": 0.20,
    "Rainfall Deficit": 0.15,
    "Vegetation Dryness": 0.15,
}
SLOPE_MAX_AMPLIFICATION = 0.12
SLOPE_SATURATION_DEG = 30.0

RISK_CATEGORIES = [  # (upper bound, label, colour)
    (20, "Low", "#2ecc71"),
    (40, "Moderate", "#f1c40f"),
    (65, "High", "#ff9f1a"),
    (85, "Very High", "#ff4d2e"),
    (100.0001, "Extreme", "#b3001b"),
]

SPREAD_CATEGORIES = [  # (upper bound of spread index, label)
    (25, "Low / Creeping Spread"),
    (50, "Moderate Spread"),
    (75, "High Surface Spread"),
    (10_000, "Rapid / Crown-Fire Potential"),
]

# --- Spatial triage -------------------------------------------------------------
P1_KM, P1_KM_SEVERE, P1_SEVERE_SCORE = 5.0, 8.0, 75
P2_KM, P2_KM_SEVERE, P2_SEVERE_SCORE = 15.0, 20.0, 65
P3_KM = 30.0
RING_KM = 5.0

# --- Anomaly detection ----------------------------------------------------------
ISO_CONTAMINATION = 0.2
ISO_MIN_POINTS = 5
FRP_FALLBACK_MW = 50.0
HIGH_FRP_MW = 30.0

# --- Map performance caps (live feeds can contain thousands of points) -----
MAX_PULSE_MARKERS = 250
MAX_RINGS = 60

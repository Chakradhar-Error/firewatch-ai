import sys
from pathlib import Path
from unittest import mock

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import settings as cfg
from modules import data_ingestion as di
from modules.hotspot_processor import process_hotspots, normalize_confidence
from modules.response_engine import generate_actionable_recommendations
from modules.risk_engine import calculate_wildfire_risk, evaluate_spread_risk, downwind_cardinal
from modules.spatial_analysis import assess_threatened_areas, haversine_km, tier_for_distance
from modules.weather_service import fetch_open_meteo_weather

CSV = "latitude,longitude,brightness,confidence,frp,acq_date,acq_time\n17.7,80.9,340,h,30,2026-03-14,842\n"


def test_haversine_known_distance():
    assert haversine_km(0, 0, 0, 1) == pytest.approx(111.19, abs=0.2)


def test_risk_bounded_and_sums():
    r = calculate_wildfire_risk(60, 0, 100, 0, 1, 40)
    assert r["score"] <= 100
    assert sum(r["contributions"].values()) == pytest.approx(r["score"], abs=0.3)
    assert calculate_wildfire_risk(15, 85, 0, 15, 0, 0)["score"] == 0


def test_risk_demo_conditions():
    r = calculate_wildfire_risk(38.5, 21, 26, 0, 0.78, 14)
    assert 65 <= r["score"] < 85 and r["category"] == "Very High"


def test_downwind():
    assert downwind_cardinal(225) == "NE"
    assert evaluate_spread_risk(26, 225, 21, 14)["predominant_spread_direction"] == "NE"


def test_tiers_widen_with_severity():
    assert tier_for_distance(7, 60) == "P2"
    assert tier_for_distance(7, 80) == "P1"
    assert tier_for_distance(40, 90) == "P4"


def test_confidence():
    assert [normalize_confidence(x) for x in ("h", "N", "low", 85, 10)] == ["High", "Nominal", "Low", "High", "Low"]


def test_pipeline_demo():
    hs = process_hotspots(di.load_demo_hotspots())
    assert len(hs) == 6 and (hs["data_source_type"] == di.DEMO_TAG).all()
    risk = calculate_wildfire_risk(38.5, 21, 26, 0, 0.78, 14)
    spread = evaluate_spread_risk(26, 225, 21, 14)
    thr = assess_threatened_areas(hs, di.load_demo_settlements(), risk["score"], "NE")
    nel = thr[thr["Asset Name"].str.startswith("Nellipaka")].iloc[0]
    assert nel["Tier"] == "P1" and nel["Distance (km)"] < 2
    wx = {"temperature_c": 38.5, "humidity_pct": 21, "wind_speed_kmh": 26, "rainfall_24h_mm": 0}
    recs = generate_actionable_recommendations(risk, spread, wx, thr, hs)
    assert recs[0]["priority"].startswith("IMMEDIATE") and all(r["trigger"] for r in recs)


def test_empty_hotspots_safe():
    hs = process_hotspots(pd.DataFrame())
    thr = assess_threatened_areas(hs, di.load_demo_settlements(), 50, "NE")
    assert (thr["Tier"] == "P4").all()


def test_normalize_viirs_columns():
    df = di.normalize_firms_df(pd.read_csv(__import__("io").StringIO(CSV)), "x")
    assert df.loc[0, "observation_timestamp"] == "2026-03-14 08:42 UTC"


# ---- live FIRMS (mocked network) ---------------------------------------------
def _resp(text, status=200):
    m = mock.Mock(status_code=status, text=text)
    m.raise_for_status = mock.Mock()
    return m


@pytest.fixture
def tmp_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(cfg, "LIVE_CACHE_CSV", tmp_path / "c.csv")
    monkeypatch.setattr(cfg, "LIVE_CACHE_META", tmp_path / "c.json")
    monkeypatch.setattr(cfg, "BACKUP_REAL_FIRMS_CSV", tmp_path / "backup.csv")
    return tmp_path


def test_live_success_then_cache_fallback(tmp_cache):
    import requests
    with mock.patch.object(di.requests, "get", return_value=_resp(CSV)):
        df, msg = di.fetch_live_nasa_firms("78,16,83,20", 1, map_key="K")
    assert msg.startswith("LIVE") and len(df) == 1
    with mock.patch.object(di.requests, "get", side_effect=requests.ConnectionError()):
        df2, msg2 = di.fetch_live_nasa_firms("78,16,83,20", 1, map_key="K")
    assert "CACHED" in msg2 and len(df2) == 1


def test_live_invalid_key_and_backup(tmp_cache):
    (tmp_cache / "backup.csv").write_text(CSV)
    with mock.patch.object(di.requests, "get", return_value=_resp("Invalid MAP_KEY")):
        df, msg = di.fetch_live_nasa_firms("78,16,83,20", 1, map_key="bad")
    assert "BACKUP REAL" in msg and len(df) == 1


def test_live_zero_rows_not_faked(tmp_cache):
    with mock.patch.object(di.requests, "get", return_value=_resp("latitude,longitude,brightness,frp,confidence\n")):
        df, msg = di.fetch_live_nasa_firms("78,16,83,20", 1, map_key="K")
    assert df.empty and "no active fire" in msg


def test_no_key_no_fallback(tmp_cache):
    df, msg = di.fetch_live_nasa_firms("78,16,83,20", 1, map_key="")
    assert df.empty and "MAP_KEY" in msg


def test_bad_bbox():
    df, msg = di.fetch_live_nasa_firms("1,2,3", 1, map_key="K")
    assert df.empty and "Invalid" in msg


# ---- weather -------------------------------------------------------------------
def test_weather_live_parse():
    hours = [f"2026-03-14T{h:02d}:00" for h in range(24)] + [f"2026-03-15T{h:02d}:00" for h in range(24)]
    js = {"current": {"time": "2026-03-15T10:00", "temperature_2m": 33.1, "relative_humidity_2m": 30,
                      "wind_speed_10m": 12, "wind_direction_10m": 200, "precipitation": 0},
          "hourly": {"time": hours, "precipitation": [1.0] * 48}}
    m = mock.Mock(); m.raise_for_status = mock.Mock(); m.json.return_value = js
    with mock.patch("modules.weather_service.requests.get", return_value=m):
        w = fetch_open_meteo_weather(17.7, 80.9, di.load_demo_weather())
    assert w["is_live"] and w["temperature_c"] == 33.1 and w["rainfall_24h_mm"] == 24.0


def test_weather_offline_fallback():
    import requests
    with mock.patch("modules.weather_service.requests.get", side_effect=requests.Timeout()):
        w = fetch_open_meteo_weather(17.7, 80.9, di.load_demo_weather())
    assert not w["is_live"] and "OFFLINE" in w["source"]

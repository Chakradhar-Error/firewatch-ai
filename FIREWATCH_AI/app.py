import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from config.settings import DEFAULT_REGION, FIRMS_SOURCES, NASA_FIRMS_MAP_KEY
from modules.data_ingestion import (
    load_demo_hotspots,
    load_demo_settlements,
    load_demo_weather,
    parse_uploaded_firms_csv,
    parse_uploaded_settlements,
    fetch_live_nasa_firms,
    load_cached_live,
    load_backup_real_csv,
    filter_to_bbox,
)
from modules.weather_service import fetch_open_meteo_weather
from modules.hotspot_processor import process_hotspots
from modules.risk_engine import calculate_wildfire_risk, evaluate_spread_risk
from modules.spatial_analysis import assess_threatened_areas
from modules.response_engine import generate_actionable_recommendations
from modules.visualizer import (
    build_risk_gauge,
    build_factor_breakdown_chart,
    build_frp_chart,
    build_interactive_map,
)

st.set_page_config(page_title="FIREWATCH AI | Wildfire Risk & Disaster Response",
                   page_icon="🔥", layout="wide", initial_sidebar_state="expanded")

st.markdown("""
<style>
.block-container{padding-top:1.4rem;max-width:1500px;}
.fw-hero{background:linear-gradient(120deg,#2a0d08 0%,#1a1020 45%,#0b1220 100%);border:1px solid rgba(255,106,43,.35);
  border-radius:16px;padding:18px 26px;margin-bottom:14px;position:relative;overflow:hidden;}
.fw-hero:after{content:"";position:absolute;right:-60px;top:-60px;width:240px;height:240px;border-radius:50%;
  background:radial-gradient(circle,rgba(255,106,43,.45),rgba(255,106,43,0) 70%);animation:glow 3s ease-in-out infinite;}
@keyframes glow{0%,100%{opacity:.5;transform:scale(1)}50%{opacity:1;transform:scale(1.15)}}
.fw-hero h1{margin:0;font-size:1.9rem;letter-spacing:.5px;}
.fw-hero p{margin:4px 0 0;color:#a9b4c8;font-size:.9rem;}
.fw-live{display:inline-block;padding:3px 11px;border-radius:99px;font-size:.75rem;font-weight:700;margin-right:8px;}
.fw-live.on{background:rgba(46,204,113,.16);color:#2ecc71;border:1px solid #2ecc71;}
.fw-live.off{background:rgba(255,159,26,.14);color:#ff9f1a;border:1px solid #ff9f1a;}
.fw-live.sim{background:rgba(120,130,150,.18);color:#b8c1d4;border:1px solid #7a8499;}
div[data-testid="stMetric"]{background:linear-gradient(160deg,#151c2c,#0f1522);border:1px solid rgba(255,255,255,.08);
  border-radius:14px;padding:14px 16px;box-shadow:0 4px 18px rgba(0,0,0,.35);}
div[data-testid="stMetricValue"]{font-size:1.55rem;}
.fw-card{background:#121826;border:1px solid rgba(255,255,255,.08);border-left:5px solid var(--c);border-radius:10px;
  padding:12px 16px;margin-bottom:10px;}
.fw-card .tag{font-size:.7rem;font-weight:800;letter-spacing:.6px;color:var(--c);}
.fw-card .cat{font-size:.72rem;color:#8e99b0;margin-left:8px;}
.fw-card .act{font-size:1rem;margin:4px 0;}
.fw-card .ev{font-size:.82rem;color:#9aa6bd;font-style:italic;}
section[data-testid="stSidebar"]{border-right:1px solid rgba(255,106,43,.25);}
</style>
""", unsafe_allow_html=True)

# ------------------------------------------------------------------ sidebar
st.sidebar.markdown("## 🔥 FIREWATCH AI")
st.sidebar.header("1. Data Source & Mode")
data_mode = st.sidebar.radio(
    "Hotspot Observation Source",
    options=["Demo Scenario (Simulated Records)", "Upload NASA FIRMS CSV",
             "Live NASA FIRMS API (Requires MAP_KEY)"],
    index=0,
)
weather_mode = st.sidebar.radio(
    "Meteorological Data Source",
    options=["Demo Scenario Weather (Offline Ready)", "Live Open-Meteo Forecast API"],
    index=0,
)
confidence_filter = st.sidebar.selectbox("Hotspot Confidence Filter",
                                         options=["All", "Nominal & High", "High Only"], index=0)


@st.cache_data(ttl=600, show_spinner="Contacting NASA FIRMS…")
def _cached_live_fetch(bbox, days, key, source):
    return fetch_live_nasa_firms(bbox=bbox, days=days, map_key=key, source=source)


@st.cache_data(ttl=600, show_spinner="Fetching Open-Meteo weather…")
def _cached_weather(lat, lon, _fallback):
    return fetch_open_meteo_weather(lat, lon, fallback_df=_fallback)


demo_weather_df = load_demo_weather()
settlements_df = load_demo_settlements()

raw_hotspots = pd.DataFrame()
hotspot_status_msg = ""
hotspot_mode_kind = "sim"  # sim | live | fallback

if data_mode == "Demo Scenario (Simulated Records)":
    raw_hotspots = load_demo_hotspots()
    hotspot_status_msg = "SIMULATED DEMO DATASET (Eastern Ghats / Bhadrachalam-Kothagudem Forest Belt)"
elif data_mode == "Upload NASA FIRMS CSV":
    uploaded_file = st.sidebar.file_uploader("Upload FIRMS CSV (VIIRS/MODIS)", type=["csv"])
    if uploaded_file is not None:
        raw_hotspots, hotspot_status_msg = parse_uploaded_firms_csv(uploaded_file)
        hotspot_mode_kind = "live" if not raw_hotspots.empty else "fallback"
    else:
        backup = load_backup_real_csv()
        if backup is not None:
            raw_hotspots, hotspot_status_msg = backup
            hotspot_mode_kind = "fallback"
        else:
            raw_hotspots = load_demo_hotspots()
            hotspot_status_msg = "Awaiting CSV upload — showing SIMULATED demo dataset as placeholder."
else:
    st.sidebar.subheader("Live NASA FIRMS")
    typed_key = st.sidebar.text_input("MAP_KEY", value="", type="password",
                                      help="Free key: https://firms.modaps.eosdis.nasa.gov/api/map_key/ — "
                                           "or set NASA_FIRMS_MAP_KEY as an environment variable.")
    try:
        secret_key = st.secrets.get("NASA_FIRMS_MAP_KEY", "")
    except Exception:  # noqa: BLE001
        secret_key = ""
    map_key = (typed_key or NASA_FIRMS_MAP_KEY or secret_key or "").strip()
    sensor_label = st.sidebar.selectbox("Satellite sensor", list(FIRMS_SOURCES))
    bbox_input = st.sidebar.text_input("Bounding Box (W,S,E,N)", value=DEFAULT_REGION["bbox"])
    days_input = st.sidebar.slider("Lookback Days", 1, 5, 1)
    if st.sidebar.button("🔄 Refresh live data"):
        st.cache_data.clear()
    raw_hotspots, hotspot_status_msg = _cached_live_fetch(bbox_input, days_input, map_key, FIRMS_SOURCES[sensor_label])
    hotspot_mode_kind = "live" if hotspot_status_msg.startswith("LIVE") else "fallback"
    if not map_key:
        st.sidebar.info("No MAP_KEY — using cached / backup real data if available.")
    if hotspot_mode_kind == "fallback":
        st.sidebar.warning(hotspot_status_msg)
    if raw_hotspots.empty and hotspot_mode_kind == "fallback":
        raw_hotspots = load_demo_hotspots()
        hotspot_status_msg += " | No real data available, showing SIMULATED demo dataset."
        hotspot_mode_kind = "sim"

st.sidebar.markdown("**Optional:** custom settlements / infrastructure")
set_file = st.sidebar.file_uploader("Settlements CSV (asset_name, asset_type, latitude, longitude, population_or_capacity)",
                                    type=["csv"], key="settle")
if set_file is not None:
    try:
        settlements_df = parse_uploaded_settlements(set_file)
    except Exception as exc:  # noqa: BLE001
        st.sidebar.error(f"Settlements CSV error: {exc}")

hotspots_df = process_hotspots(raw_hotspots, min_confidence=confidence_filter)

# Focus point: strongest hotspot (a mean over a wide live bbox can land nowhere useful)
if not hotspots_df.empty:
    focus = hotspots_df.iloc[0]
    center_lat, center_lon = float(focus["latitude"]), float(focus["longitude"])
else:
    center_lat, center_lon = DEFAULT_REGION["center_lat"], DEFAULT_REGION["center_lon"]

# ------------------------------------------------------------------ weather
if weather_mode == "Live Open-Meteo Forecast API":
    weather = _cached_weather(round(center_lat, 2), round(center_lon, 2), demo_weather_df)
else:
    row = demo_weather_df.iloc[0]
    weather = {
        "temperature_c": float(row["temperature_c"]), "humidity_pct": float(row["humidity_pct"]),
        "wind_speed_kmh": float(row["wind_speed_kmh"]), "wind_direction_deg": float(row["wind_direction_deg"]),
        "rainfall_24h_mm": float(row["rainfall_24h_mm"]), "timestamp": str(row["observation_time"]),
        "source": f"Simulated Demo Weather ({row['station_name']})", "is_live": False,
    }

st.sidebar.markdown("---")
st.sidebar.header("2. Environmental & Terrain Inputs")
st.sidebar.caption("Auto-filled from the selected weather source — adjust to test sensitivity.")
wk = f"{weather_mode}|{round(center_lat, 2)}|{round(center_lon, 2)}|{weather['source']}"  # reset sliders on source change
temp_c = st.sidebar.slider("Ambient Temperature (°C)", 0.0, 50.0, min(50.0, max(0.0, float(weather["temperature_c"]))), 0.5, key=f"t{wk}")
humidity_pct = st.sidebar.slider("Relative Humidity (%)", 0.0, 100.0, min(100.0, max(0.0, float(weather["humidity_pct"]))), 1.0, key=f"h{wk}")
wind_kmh = st.sidebar.slider("Wind Speed (km/h)", 0.0, 80.0, min(80.0, float(weather["wind_speed_kmh"])), 1.0, key=f"w{wk}")
wind_dir = st.sidebar.slider("Wind Direction (Degrees, from)", 0, 359, int(weather["wind_direction_deg"]) % 360, 5, key=f"d{wk}")
rainfall_mm = st.sidebar.slider("24h Rainfall (mm)", 0.0, 50.0, min(50.0, float(weather["rainfall_24h_mm"])), 0.5, key=f"r{wk}")
ndvi_dryness = st.sidebar.slider("Vegetation Dryness Index (0=Wet, 1=Parched)", 0.0, 1.0, 0.78, 0.02)
slope_deg = st.sidebar.slider("Dominant Terrain Slope (Degrees)", 0.0, 40.0, 14.0, 1.0)

effective_weather = {**weather, "temperature_c": temp_c, "humidity_pct": humidity_pct,
                     "wind_speed_kmh": wind_kmh, "wind_direction_deg": wind_dir, "rainfall_24h_mm": rainfall_mm}

# ------------------------------------------------------------------ engines
risk_result = calculate_wildfire_risk(temp_c, humidity_pct, wind_kmh, rainfall_mm, ndvi_dryness, slope_deg)
spread_result = evaluate_spread_risk(wind_kmh, wind_dir, humidity_pct, slope_deg)
threatened_df = assess_threatened_areas(hotspots_df, settlements_df, risk_result["score"],
                                        spread_result["predominant_spread_direction"])
recommendations = generate_actionable_recommendations(risk_result, spread_result, effective_weather,
                                                      threatened_df, hotspots_df)

# ------------------------------------------------------------------ header
hs_badge = {"live": ("on", "● LIVE SATELLITE DATA"), "fallback": ("off", "● OFFLINE / BACKUP REAL DATA"),
            "sim": ("sim", "● SIMULATED DEMO DATA")}[hotspot_mode_kind]
wx_badge = ("on", "● LIVE WEATHER") if weather.get("is_live") else ("sim", "● OFFLINE / SIMULATED WEATHER")
st.markdown(
    f'<div class="fw-hero"><h1>🔥 FIREWATCH AI — Wildfire Risk & Disaster Response</h1>'
    f'<p>CipherCop 2026 · Track 2: AI for Disaster Resilience · Team NullPointerExceptionists</p>'
    f'<p style="margin-top:10px"><span class="fw-live {hs_badge[0]}">{hs_badge[1]}</span>'
    f'<span class="fw-live {wx_badge[0]}">{wx_badge[1]}</span></p></div>',
    unsafe_allow_html=True)
st.info(f"**Hotspot Source:** {hotspot_status_msg}  |  **Weather Source:** {weather['source']}  |  "
        f"**Observation Timestamp:** {weather['timestamp']}")

# ------------------------------------------------------------------ KPIs
high_int = int((hotspots_df["intensity_flag"] == "Anomalous High-Intensity").sum()) if not hotspots_df.empty else 0
critical_count = int((threatened_df["Status"] == "CRITICAL").sum()) if not threatened_df.empty else 0
high_count = int((threatened_df["Status"] == "HIGH").sum()) if not threatened_df.empty else 0
k1, k2, k3, k4 = st.columns(4)
k1.metric("Wildfire Risk Score", f"{risk_result['score']} / 100", f"{risk_result['category']} Risk", delta_color="inverse")
k2.metric("Active Thermal Hotspots", f"{len(hotspots_df)}", f"{high_int} ML-flagged anomalies", delta_color="off")
k3.metric("Spread-Risk Assessment", spread_result["spread_category"],
          f"Wind {wind_kmh:.0f} km/h → {spread_result['predominant_spread_direction']}", delta_color="off")
k4.metric("Threatened Settlements / Assets", f"{critical_count + high_count} Priority",
          f"{critical_count} Immediate (P1) | {high_count} High (P2)", delta_color="inverse")
st.markdown("")

# ------------------------------------------------------------------ map + diagnostics
col_map, col_diag = st.columns([1.45, 1.0])
with col_map:
    st.subheader("Geospatial Situation & Proximity Map")
    st.caption("Pulsing fire markers scale with Fire Radiative Power (red = ML anomaly). Dashed rings = 5 km "
               "evacuation buffer. Use the layer control for satellite imagery and an FRP heatmap.")
    fmap = build_interactive_map(center_lat, center_lon, DEFAULT_REGION["zoom"], hotspots_df, threatened_df,
                                 wind_dir_deg=wind_dir, spread_direction=spread_result["predominant_spread_direction"])
    st_folium(fmap, width=None, height=560, returned_objects=[])

with col_diag:
    st.subheader("Explainable Risk & Spread Assessment")
    st.plotly_chart(build_risk_gauge(risk_result["score"], risk_result["category"], risk_result["color"]),
                    use_container_width=True)
    st.plotly_chart(build_factor_breakdown_chart(risk_result["contributions"]), use_container_width=True)
    st.markdown(f"**Primary Risk Drivers:** {', '.join(risk_result['top_drivers']) if risk_result['top_drivers'] else 'Baseline conditions'}")
    st.caption(f"**Spread Advisory:** {spread_result['spread_category']} (Index: {spread_result['spread_index']}). "
               f"{spread_result['disclaimer']}")

if not hotspots_df.empty:
    st.plotly_chart(build_frp_chart(hotspots_df), use_container_width=True)

st.markdown("---")

# ------------------------------------------------------------------ recommendations
st.subheader("Actionable Emergency Response Recommendations")
st.caption("Each recommendation is linked to a measured threshold, hotspot intensity, or settlement proximity.")
_COL = {"IMMEDIATE": "#ff1f3d", "URGENT": "#ff9f1a", "OPERATIONAL": "#4da3ff"}
for rec in recommendations:
    c = _COL[rec["priority"].split()[0]]
    st.markdown(
        f'<div class="fw-card" style="--c:{c}"><span class="tag">{rec["priority"].upper()}</span>'
        f'<span class="cat">{rec["category"]}</span><div class="act">{rec["action"]}</div>'
        f'<div class="ev">Triggering evidence: {rec["trigger"]}</div></div>', unsafe_allow_html=True)

# ------------------------------------------------------------------ tables
tab_threat, tab_hotspots, tab_weather, tab_limits = st.tabs([
    "Threatened Settlements & Infrastructure", "Active Fire Hotspots Log",
    "Regional Weather Stations", "Methodology & Limitations"])

with tab_threat:
    if not threatened_df.empty:
        cols = ["Asset Name", "Type", "Population / Capacity", "Nearest Hotspot", "Distance (km)",
                "Nearest FRP (MW)", "Evacuation Priority"]
        st.dataframe(threatened_df[cols], use_container_width=True, hide_index=True)
    else:
        st.write("No settlement records loaded.")
    if not hotspots_df.empty and data_mode != "Demo Scenario (Simulated Records)":
        st.caption("Built-in settlements are in the Bhadrachalam region. For other regions upload your own "
                   "settlements CSV in the sidebar (OpenStreetMap / HDX exports work).")

with tab_hotspots:
    if not hotspots_df.empty:
        hs_cols = ["hotspot_id", "latitude", "longitude", "brightness", "frp", "confidence_label",
                   "intensity_flag", "observation_timestamp", "data_source_type"]
        st.dataframe(hotspots_df[[c for c in hs_cols if c in hotspots_df.columns]],
                     use_container_width=True, hide_index=True)
        st.download_button("⬇ Download hotspot log (CSV)", hotspots_df.to_csv(index=False).encode(),
                           "firewatch_hotspots.csv", "text/csv")
    else:
        st.write("No hotspots match the current filter criteria.")

with tab_weather:
    st.dataframe(demo_weather_df, use_container_width=True, hide_index=True)

with tab_limits:
    st.markdown("""
    ### Model Transparency, Data Provenance & Limitations
    1. **Risk Score Scope:** The 0-100 score is a transparent weighted hazard index — temperature (25%), humidity deficit (25%), wind (20%), 24 h rainfall deficit (15%), vegetation dryness (15%) — amplified up to +12% by slope and capped at 100. It measures environmental susceptibility, **not** ignition probability.
    2. **Spread Estimation vs. Physical Simulation:** The spread category is a meteorological heuristic, **not** a Rothermel/FARSITE simulation.
    3. **Satellite Data Integrity:** Demo hotspots are synthetic and labelled `SIMULATED DEMO DATA`. Live mode pulls NASA FIRMS near-real-time detections; if the API is unreachable the app uses the last cached live result, then a backup real FIRMS CSV — each clearly labelled.
    4. **Spatial Proximity:** Haversine straight-line distance; no road routing or natural firebreaks.
    5. **Live-data caveat:** FIRMS detections are thermal anomalies (can include industrial or agricultural burning); satellite overpasses are not continuous.
    """)

"""Hotspot / settlement ingestion: demo, uploaded FIRMS CSV, live FIRMS API.

Live fetch fallback chain (every step is labelled, nothing is silently faked):
    live API  ->  last cached live result  ->  backup real FIRMS CSV  ->  (caller decides)
"""
from __future__ import annotations

import io
import json
from datetime import datetime, timezone

import pandas as pd
import requests

from config import settings as cfg

DEMO_TAG = "SIMULATED DEMO DATA"


# ----------------------------------------------------------------------------
# Normalisation
# ----------------------------------------------------------------------------
def _fmt_time(v) -> str:
    s = str(v).strip().replace(":", "").split(".")[0].zfill(4)[-4:]
    return f"{s[:2]}:{s[2:]}"


def normalize_firms_df(df: pd.DataFrame, source_tag: str) -> pd.DataFrame:
    """Normalise any FIRMS VIIRS/MODIS CSV to the schema the app uses."""
    df = df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    if "bright_ti4" in df.columns:
        df["brightness"] = df["bright_ti4"] if "brightness" not in df.columns else df["brightness"]
    if "latitude" not in df.columns or "longitude" not in df.columns:
        raise ValueError("CSV must contain 'latitude' and 'longitude' columns.")
    df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
    df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")
    df = df.dropna(subset=["latitude", "longitude"])
    df = df[df["latitude"].between(-90, 90) & df["longitude"].between(-180, 180)]
    if "brightness" not in df.columns:
        df["brightness"] = 330.0
    df["brightness"] = pd.to_numeric(df["brightness"], errors="coerce").fillna(330.0)
    if "frp" not in df.columns:
        df["frp"] = 10.0
    df["frp"] = pd.to_numeric(df["frp"], errors="coerce").fillna(0.0)
    if "confidence" not in df.columns:
        df["confidence"] = "n"
    if "acq_date" in df.columns:
        t = df["acq_time"].map(_fmt_time) if "acq_time" in df.columns else "00:00"
        ts = pd.to_datetime(df["acq_date"].astype(str) + " " + (t if isinstance(t, pd.Series) else pd.Series(t, index=df.index)),
                            errors="coerce", utc=True)
        df["observation_timestamp"] = ts.dt.strftime("%Y-%m-%d %H:%M UTC").fillna("unknown")
    else:
        df["observation_timestamp"] = "unknown"
    df["data_source_type"] = source_tag
    return df.reset_index(drop=True)


# ----------------------------------------------------------------------------
# Demo + settlements + weather
# ----------------------------------------------------------------------------
def load_demo_hotspots() -> pd.DataFrame:
    return normalize_firms_df(pd.read_csv(cfg.DEMO_HOTSPOTS_CSV), DEMO_TAG)


def load_demo_weather() -> pd.DataFrame:
    return pd.read_csv(cfg.DEMO_WEATHER_CSV)


def _normalize_settlements(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    required = {"asset_name", "asset_type", "latitude", "longitude"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Settlement CSV missing columns: {sorted(missing)}")
    if "population_or_capacity" not in df.columns:
        df["population_or_capacity"] = "n/a"
    df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
    df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")
    return df.dropna(subset=["latitude", "longitude"]).reset_index(drop=True)


def load_demo_settlements() -> pd.DataFrame:
    return _normalize_settlements(pd.read_csv(cfg.DEMO_SETTLEMENTS_CSV))


def parse_uploaded_settlements(file) -> pd.DataFrame:
    return _normalize_settlements(pd.read_csv(file))


# ----------------------------------------------------------------------------
# Uploaded FIRMS CSV
# ----------------------------------------------------------------------------
def parse_uploaded_firms_csv(uploaded_file) -> tuple[pd.DataFrame, str]:
    try:
        raw = pd.read_csv(uploaded_file)
        df = normalize_firms_df(raw, "UPLOADED FIRMS CSV (user-provided, verify provenance)")
        return df, f"UPLOADED FIRMS CSV — {len(df)} detections parsed"
    except Exception as exc:  # noqa: BLE001
        return pd.DataFrame(), f"Could not parse uploaded CSV: {exc}"


# ----------------------------------------------------------------------------
# Live NASA FIRMS API (+ cache + backup)
# ----------------------------------------------------------------------------
def _parse_bbox(bbox: str) -> str:
    parts = [p.strip() for p in bbox.split(",")]
    if len(parts) != 4:
        raise ValueError("Bounding box must be 'West,South,East,North'.")
    w, s, e, n = (float(p) for p in parts)
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
        raise ValueError("Bounding box out of range or not ordered W<E, S<N.")
    return f"{w},{s},{e},{n}"


def _save_cache(df: pd.DataFrame, bbox: str, source: str) -> None:
    try:
        cfg.CACHE_DIR.mkdir(parents=True, exist_ok=True)
        df.to_csv(cfg.LIVE_CACHE_CSV, index=False)
        cfg.LIVE_CACHE_META.write_text(json.dumps({
            "fetched_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "bbox": bbox, "source": source, "rows": int(len(df)),
        }))
    except OSError:
        pass  # caching is best-effort


def load_cached_live() -> tuple[pd.DataFrame, str] | None:
    if not cfg.LIVE_CACHE_CSV.exists():
        return None
    try:
        df = pd.read_csv(cfg.LIVE_CACHE_CSV)
        meta = json.loads(cfg.LIVE_CACHE_META.read_text()) if cfg.LIVE_CACHE_META.exists() else {}
        when = meta.get("fetched_at_utc", "unknown time")
        df["data_source_type"] = f"CACHED LIVE NASA FIRMS (fetched {when})"
        return df, f"CACHED copy of live NASA FIRMS data fetched {when} ({len(df)} detections)"
    except Exception:  # noqa: BLE001
        return None


def load_backup_real_csv() -> tuple[pd.DataFrame, str] | None:
    if not cfg.BACKUP_REAL_FIRMS_CSV.exists():
        return None
    try:
        df = normalize_firms_df(pd.read_csv(cfg.BACKUP_REAL_FIRMS_CSV), "BACKUP REAL NASA FIRMS CSV (offline)")
        return df, f"BACKUP REAL FIRMS CSV — {len(df)} detections (offline file)"
    except Exception:  # noqa: BLE001
        return None


def filter_to_bbox(df: pd.DataFrame, bbox: str) -> pd.DataFrame:
    w, s, e, n = (float(p) for p in _parse_bbox(bbox).split(","))
    return df[df["longitude"].between(w, e) & df["latitude"].between(s, n)].reset_index(drop=True)


def fetch_live_nasa_firms(bbox: str, days: int = 1, map_key: str | None = None,
                          source: str = "VIIRS_SNPP_NRT", allow_fallback: bool = True
                          ) -> tuple[pd.DataFrame, str]:
    """Query NASA FIRMS area API. Returns (dataframe, status message).

    On failure falls back to cached live data, then the backup real CSV (if
    allow_fallback). A live call that succeeds with zero rows returns an empty
    frame (genuinely no active fires) - it never substitutes fake data.
    """
    key = (map_key or cfg.NASA_FIRMS_MAP_KEY or "").strip()
    days = int(min(max(days, 1), 5))
    try:
        bbox_clean = _parse_bbox(bbox)
    except ValueError as exc:
        return pd.DataFrame(), f"Invalid bounding box: {exc}"

    def _fallback(reason: str) -> tuple[pd.DataFrame, str]:
        if allow_fallback:
            for loader in (load_cached_live, load_backup_real_csv):
                got = loader()
                if got is not None:
                    df, msg = got
                    df = filter_to_bbox(df, bbox_clean) if len(df) else df
                    return df, f"{reason} → using {msg}"
        return pd.DataFrame(), reason

    if not key:
        return _fallback("No NASA FIRMS MAP_KEY provided")

    url = f"{cfg.FIRMS_AREA_URL}/{key}/{source}/{bbox_clean}/{days}"
    try:
        resp = requests.get(url, timeout=cfg.HTTP_TIMEOUT_S)
        resp.raise_for_status()
        text = resp.text.strip()
    except requests.RequestException as exc:
        return _fallback(f"Live FIRMS request failed ({type(exc).__name__})")

    first_line = text.splitlines()[0].lower() if text else ""
    if "latitude" not in first_line:
        # FIRMS returns plain-text errors (e.g. "Invalid MAP_KEY") with HTTP 200.
        return _fallback(f"FIRMS rejected the request: {text[:120] or 'empty response'}")

    try:
        df = pd.read_csv(io.StringIO(text))
    except Exception as exc:  # noqa: BLE001
        return _fallback(f"Could not parse FIRMS response ({exc})")

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if df.empty:
        return pd.DataFrame(), f"LIVE NASA FIRMS ({source}) at {stamp}: no active fire detections in this area/window"
    df = normalize_firms_df(df, f"LIVE NASA FIRMS ({source})")
    _save_cache(df, bbox_clean, source)
    return df, f"LIVE NASA FIRMS ({source}) — {len(df)} detections, last {days} day(s), retrieved {stamp}"

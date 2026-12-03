"""Plotly charts and the Folium map with radiant, pulsing fire hotspots."""
from __future__ import annotations

import folium
import plotly.graph_objects as go
from folium import plugins
from branca.element import Element

from config import settings as cfg

_BG = "rgba(0,0,0,0)"
_FONT = dict(color="#e8ecf4")

PULSE_CSS = """
<style>
.fw-hs{position:relative;}
.fw-hs .core{position:absolute;left:50%;top:50%;width:46%;height:46%;transform:translate(-50%,-50%);
  border-radius:50%;background:radial-gradient(circle,#fff 0%,#ffe27a 28%,#ff6a1a 65%,#d81e00 100%);
  box-shadow:0 0 12px 4px rgba(255,106,26,.9),0 0 28px 10px rgba(255,60,0,.55);
  animation:fw-flicker 1.4s ease-in-out infinite;}
.fw-hs .ring{position:absolute;left:0;top:0;width:100%;height:100%;border-radius:50%;
  border:2px solid rgba(255,96,32,.95);background:radial-gradient(circle,rgba(255,96,32,.35) 0%,rgba(255,96,32,0) 70%);
  opacity:0;animation:fw-pulse 2.4s cubic-bezier(.2,.6,.3,1) infinite;}
.fw-hs .ring.r2{animation-delay:.8s}.fw-hs .ring.r3{animation-delay:1.6s}
.fw-hs.anom .core{background:radial-gradient(circle,#fff 0%,#ffb3b3 25%,#ff1f3d 65%,#7a0010 100%);
  box-shadow:0 0 14px 5px rgba(255,31,61,.95),0 0 34px 12px rgba(255,31,61,.55);}
.fw-hs.anom .ring{border-color:rgba(255,31,61,1);animation-duration:1.7s;}
@keyframes fw-pulse{0%{transform:scale(.25);opacity:.95}80%{opacity:.15}100%{transform:scale(1.9);opacity:0}}
@keyframes fw-flicker{0%,100%{transform:translate(-50%,-50%) scale(1);filter:brightness(1)}
  45%{transform:translate(-50%,-50%) scale(1.18);filter:brightness(1.3)}70%{transform:translate(-50%,-50%) scale(.92)}}
.fw-asset{position:relative;}
.fw-asset .dot{position:absolute;left:50%;top:50%;width:14px;height:14px;transform:translate(-50%,-50%);
  border-radius:50%;border:2px solid #fff;box-shadow:0 0 8px rgba(0,0,0,.6);}
.fw-asset .halo{position:absolute;left:50%;top:50%;width:14px;height:14px;transform:translate(-50%,-50%);
  border-radius:50%;animation:fw-halo 1.8s ease-out infinite;}
@keyframes fw-halo{0%{box-shadow:0 0 0 0 var(--c)}100%{box-shadow:0 0 0 22px rgba(0,0,0,0)}}
.fw-wind{font-size:30px;color:#6fd3ff;text-shadow:0 0 8px #0af;filter:drop-shadow(0 0 4px #000);}
.fw-legend{position:fixed;bottom:22px;left:12px;z-index:9999;background:rgba(11,15,23,.88);color:#e8ecf4;
  padding:10px 14px;border-radius:10px;font:12px/1.6 system-ui,sans-serif;border:1px solid rgba(255,255,255,.12);}
.fw-legend i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:7px;}
</style>
"""

STATUS_COLOR = {"CRITICAL": "#ff1f3d", "HIGH": "#ff9f1a", "MODERATE": "#f1c40f", "LOW": "#4da3ff"}


def build_risk_gauge(score: float, category: str, color: str) -> go.Figure:
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=score,
        number={"suffix": " / 100", "font": {"size": 34, "color": "#fff"}},
        title={"text": f"<b>{category} Risk</b>", "font": {"size": 18, "color": color}},
        gauge={
            "axis": {"range": [0, 100], "tickcolor": "#8892a6"},
            "bar": {"color": color, "thickness": 0.28},
            "bgcolor": "rgba(255,255,255,.04)", "borderwidth": 0,
            "steps": [{"range": [0, 20], "color": "rgba(46,204,113,.25)"},
                      {"range": [20, 40], "color": "rgba(241,196,15,.25)"},
                      {"range": [40, 65], "color": "rgba(255,159,26,.25)"},
                      {"range": [65, 85], "color": "rgba(255,77,46,.28)"},
                      {"range": [85, 100], "color": "rgba(179,0,27,.40)"}],
            "threshold": {"line": {"color": "#fff", "width": 3}, "thickness": .8, "value": score},
        }))
    fig.update_layout(height=250, margin=dict(l=20, r=20, t=50, b=10), paper_bgcolor=_BG, font=_FONT)
    return fig


def build_factor_breakdown_chart(contributions: dict) -> go.Figure:
    items = sorted(contributions.items(), key=lambda kv: kv[1])
    names = [k for k, _ in items]
    vals = [v for _, v in items]
    fig = go.Figure(go.Bar(
        x=vals, y=names, orientation="h",
        marker=dict(color=vals, colorscale=[[0, "#ffd24a"], [1, "#ff3d1f"]], line=dict(width=0)),
        text=[f"+{v:.1f} pts" for v in vals], textposition="outside", cliponaxis=False,
        hovertemplate="%{y}: %{x:.1f} pts<extra></extra>"))
    fig.update_layout(title=dict(text="Point contribution to risk score", font=dict(size=14)),
                      height=300, margin=dict(l=10, r=50, t=40, b=10), paper_bgcolor=_BG, plot_bgcolor=_BG,
                      font=_FONT, xaxis=dict(gridcolor="rgba(255,255,255,.07)", zeroline=False),
                      yaxis=dict(automargin=True))
    return fig


def build_frp_chart(hotspots_df) -> go.Figure:
    fig = go.Figure()
    if hotspots_df is not None and not hotspots_df.empty:
        top = hotspots_df.head(15)
        colors = ["#ff1f3d" if f == "Anomalous High-Intensity" else "#ff8a2b" for f in top["intensity_flag"]]
        fig.add_bar(x=top["hotspot_id"], y=top["frp"], marker_color=colors,
                    hovertemplate="%{x}: %{y:.1f} MW<extra></extra>")
    fig.update_layout(title=dict(text="Top hotspots by Fire Radiative Power (MW) — red = ML anomaly", font=dict(size=14)),
                      height=260, margin=dict(l=10, r=10, t=40, b=10), paper_bgcolor=_BG, plot_bgcolor=_BG,
                      font=_FONT, yaxis=dict(gridcolor="rgba(255,255,255,.07)"))
    return fig


def _hs_icon(frp: float, anomalous: bool) -> folium.DivIcon:
    size = int(min(120, max(46, 40 + frp * 1.1)))
    cls = "fw-hs anom" if anomalous else "fw-hs"
    html = f'<div class="{cls}" style="width:{size}px;height:{size}px"><div class="ring"></div>' \
           f'<div class="ring r2"></div><div class="ring r3"></div><div class="core"></div></div>'
    return folium.DivIcon(html=html, icon_size=(size, size), icon_anchor=(size // 2, size // 2))


def _asset_icon(color: str, pulse: bool) -> folium.DivIcon:
    halo = f'<div class="halo" style="--c:{color}"></div>' if pulse else ""
    html = f'<div class="fw-asset" style="width:30px;height:30px">{halo}<div class="dot" style="background:{color}"></div></div>'
    return folium.DivIcon(html=html, icon_size=(30, 30), icon_anchor=(15, 15))


def build_interactive_map(center_lat, center_lon, zoom, hotspots_df, threatened_df,
                          wind_dir_deg: float | None = None, spread_direction: str | None = None):
    m = folium.Map(location=[center_lat, center_lon], zoom_start=zoom, tiles=None, control_scale=True)
    folium.TileLayer("CartoDB dark_matter", name="Dark map", control=True).add_to(m)
    folium.TileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri World Imagery", name="Satellite", control=True).add_to(m)
    folium.TileLayer("OpenStreetMap", name="Street map", control=True).add_to(m)
    m.get_root().header.add_child(Element(PULSE_CSS))

    has_hs = hotspots_df is not None and not hotspots_df.empty
    pulse_grp = folium.FeatureGroup(name="🔥 Pulsing hotspots", show=True)
    ring_grp = folium.FeatureGroup(name="⭕ 5 km evacuation buffers", show=True)
    asset_grp = folium.FeatureGroup(name="🏘 Settlements & infrastructure", show=True)

    if has_hs:
        ranked = hotspots_df.sort_values("frp", ascending=False)
        for i, (_, h) in enumerate(ranked.iterrows()):
            anom = h["intensity_flag"] == "Anomalous High-Intensity"
            popup = folium.Popup(
                f"<b>{h['hotspot_id']}</b><br>FRP: <b>{h['frp']:.1f} MW</b><br>Brightness: {h['brightness']:.1f} K"
                f"<br>Confidence: {h['confidence_label']}<br>Flag: {h['intensity_flag']}"
                f"<br>Observed: {h['observation_timestamp']}<br><small>{h['data_source_type']}</small>", max_width=280)
            tip = f"{h['hotspot_id']} · {h['frp']:.0f} MW"
            if i < cfg.MAX_PULSE_MARKERS:
                folium.Marker([h["latitude"], h["longitude"]], icon=_hs_icon(float(h["frp"]), anom),
                              popup=popup, tooltip=tip).add_to(pulse_grp)
            else:
                folium.CircleMarker([h["latitude"], h["longitude"]], radius=3, color="#ff6a1a", fill=True,
                                    fill_opacity=.8, weight=0, tooltip=tip).add_to(pulse_grp)
            if i < cfg.MAX_RINGS:
                folium.Circle([h["latitude"], h["longitude"]], radius=cfg.RING_KM * 1000, color="#ff3d2e",
                              weight=1.6, fill=True, fill_color="#ff3d2e", fill_opacity=.06,
                              dash_array="6 6").add_to(ring_grp)
        heat = plugins.HeatMap(hotspots_df[["latitude", "longitude", "frp"]].values.tolist(), radius=28, blur=24,
                               min_opacity=.25, name="🌡 FRP heatmap", show=False)
        heat.add_to(m)

    if threatened_df is not None and not threatened_df.empty:
        for _, a in threatened_df.iterrows():
            col = STATUS_COLOR.get(a["Status"], "#4da3ff")
            dist = a["Distance (km)"]
            folium.Marker(
                [a["latitude"], a["longitude"]], icon=_asset_icon(col, a["Status"] in ("CRITICAL", "HIGH")),
                tooltip=f"{a['Asset Name']} · {a['Tier']}",
                popup=folium.Popup(f"<b>{a['Asset Name']}</b><br>{a['Type']} — {a['Population / Capacity']}"
                                   f"<br>Nearest hotspot: {a['Nearest Hotspot']} "
                                   f"({'n/a' if dist is None or dist != dist else f'{dist} km'})"
                                   f"<br><b>{a['Evacuation Priority']}</b>", max_width=280)).add_to(asset_grp)

    for g in (ring_grp, asset_grp, pulse_grp):  # hotspots on top
        g.add_to(m)

    if wind_dir_deg is not None:
        bearing = (float(wind_dir_deg) + 180.0) % 360.0
        arrow = f'<div class="fw-wind" style="transform:rotate({bearing - 90:.0f}deg)">➤</div>'
        folium.Marker([center_lat, center_lon], icon=folium.DivIcon(html=arrow, icon_size=(30, 30), icon_anchor=(15, 15)),
                      tooltip=f"Predominant downwind spread → {spread_direction or ''} ({bearing:.0f}°)").add_to(m)

    if has_hs and len(hotspots_df) > 1:
        sw = [hotspots_df["latitude"].min(), hotspots_df["longitude"].min()]
        ne = [hotspots_df["latitude"].max(), hotspots_df["longitude"].max()]
        if sw != ne:
            m.fit_bounds([sw, ne], padding=(40, 40), max_zoom=12)

    plugins.Fullscreen().add_to(m)
    plugins.MiniMap(toggle_display=True, tile_layer="CartoDB dark_matter").add_to(m)
    folium.LayerControl(collapsed=True).add_to(m)
    legend = ('<div class="fw-legend"><b>Legend</b><br><i style="background:#ff6a1a"></i>Active hotspot (size = FRP)<br>'
              '<i style="background:#ff1f3d"></i>ML anomaly / P1 critical<br><i style="background:#ff9f1a"></i>P2 high<br>'
              '<i style="background:#f1c40f"></i>P3 moderate<br><i style="background:#4da3ff"></i>P4 routine<br>'
              '<span style="color:#6fd3ff">➤</span> downwind spread</div>')
    m.get_root().html.add_child(Element(legend))
    return m

"""Multi-Location Sri Lankan Weather Forecast Client (Open-Meteo CC BY 4.0).

Fetches 14-day weather forecasts for Sri Lankan logistics hubs and computes
a Forward-Horizon Persistence Analysis separating transient 1-day rain today
from sustained approaching rainy/heat seasons.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any
import httpx


WAREHOUSE_LOCATIONS: dict[str, dict[str, Any]] = {
    "colombo_kelaniya": {
        "location_id": "colombo_kelaniya",
        "name": "Colombo / Kelaniya Distribution Centre",
        "region": "Western Province",
        "lat": 6.9271,
        "lon": 79.8612,
        "fallback_precip": [6.5, 9.0, 12.0, 14.5, 8.0, 5.5, 4.0, 3.2, 5.0, 7.0, 6.5, 4.0, 3.0, 2.5],
        "fallback_temp": [30.2, 29.8, 29.4, 29.0, 29.5, 30.1, 30.4, 30.6, 31.0, 30.5, 30.0, 30.2, 30.6, 30.9],
    },
    "biyagama": {
        "location_id": "biyagama",
        "name": "Biyagama Export Processing Zone Warehouse",
        "region": "Gampaha District",
        "lat": 6.9461,
        "lon": 79.9889,
        "fallback_precip": [8.0, 11.0, 14.0, 12.0, 7.0, 5.0, 4.5, 3.2, 6.0, 8.5, 6.0, 4.5, 3.0, 3.5],
        "fallback_temp": [30.0, 29.6, 29.2, 29.4, 29.8, 30.1, 30.3, 30.4, 30.8, 30.2, 29.9, 30.1, 30.4, 30.7],
    },
    "kandy": {
        "location_id": "kandy",
        "name": "Kandy Central Highlands Hub",
        "region": "Central Province",
        "lat": 7.2906,
        "lon": 80.6337,
        "fallback_precip": [10.0, 12.0, 14.5, 16.0, 11.0, 9.0, 8.0, 7.0, 8.5, 10.0, 9.0, 8.0, 6.0, 6.5],
        "fallback_temp": [26.8, 26.4, 26.0, 25.8, 26.2, 26.5, 26.8, 26.9, 27.2, 26.7, 26.4, 26.6, 26.8, 27.1],
    },
    "galle": {
        "location_id": "galle",
        "name": "Galle Southern Logistics Depot",
        "region": "Southern Province",
        "lat": 6.0535,
        "lon": 80.2210,
        "fallback_precip": [5.0, 8.0, 11.0, 13.5, 7.0, 5.0, 4.5, 4.0, 4.5, 7.5, 6.0, 5.0, 4.5, 4.0],
        "fallback_temp": [30.4, 29.9, 29.5, 29.2, 29.6, 30.0, 30.2, 30.6, 30.9, 30.5, 30.1, 30.2, 30.5, 30.8],
    },
    "jaffna": {
        "location_id": "jaffna",
        "name": "Jaffna Northern Distribution Hub",
        "region": "Northern Province",
        "lat": 9.6615,
        "lon": 80.0255,
        "fallback_precip": [0.5, 1.2, 0.8, 2.0, 1.5, 0.4, 0.0, 0.2, 1.0, 2.5, 1.8, 0.5, 0.0, 0.4],
        "fallback_temp": [33.2, 33.6, 33.9, 33.4, 33.1, 33.8, 34.1, 33.9, 33.5, 33.0, 33.3, 33.7, 34.0, 33.8],
    },
}


def list_locations() -> list[dict[str, Any]]:
    return [
        {
            "location_id": loc["location_id"],
            "name": loc["name"],
            "region": loc["region"],
            "country": "Sri Lanka",
            "lat": loc["lat"],
            "lon": loc["lon"],
        }
        for loc in WAREHOUSE_LOCATIONS.values()
    ]


def search_locations(query: str) -> list[dict[str, Any]]:
    """Search preset Sri Lankan hubs + Open-Meteo global geocoding for any city/town/address."""
    q = (query or "").strip()
    if not q:
        return list_locations()

    q_lower = q.lower()
    matches: list[dict[str, Any]] = [
        loc
        for loc in list_locations()
        if q_lower in loc["name"].lower() or q_lower in loc["region"].lower()
    ]
    seen_coords = {(round(m["lat"], 2), round(m["lon"], 2)) for m in matches}

    try:
        resp = httpx.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": q, "count": 6, "language": "en", "format": "json"},
            timeout=3.5,
        )
        if resp.status_code == 200:
            for item in resp.json().get("results", []) or []:
                lat = round(float(item["latitude"]), 4)
                lon = round(float(item["longitude"]), 4)
                if (round(lat, 2), round(lon, 2)) in seen_coords:
                    continue
                seen_coords.add((round(lat, 2), round(lon, 2)))
                city = str(item.get("name", q)).strip()
                admin = str(item.get("admin1") or "").strip()
                country = str(item.get("country") or "").strip()
                region = ", ".join(p for p in (admin, country) if p) or "Global"
                clean_label = f"{city}, {country}" if country and country.lower() not in city.lower() else city
                safe_label = clean_label.replace(":", " ").strip()
                matches.append(
                    {
                        "location_id": f"custom:{lat}:{lon}:{safe_label}",
                        "name": clean_label,
                        "region": region,
                        "country": country,
                        "lat": lat,
                        "lon": lon,
                    }
                )
    except Exception:
        pass

    return matches[:8]


def resolve_location_spec(location_id: str) -> dict[str, Any]:
    """Resolve either a preset hub ID or a 'custom:<lat>:<lon>:<name>' string."""
    if location_id in WAREHOUSE_LOCATIONS:
        return WAREHOUSE_LOCATIONS[location_id]

    if isinstance(location_id, str) and location_id.startswith("custom:"):
        parts = location_id.split(":", 3)
        if len(parts) >= 3:
            try:
                lat = float(parts[1])
                lon = float(parts[2])
                label = parts[3].strip() if len(parts) > 3 and parts[3].strip() else f"Location ({lat:.2f}, {lon:.2f})"
                base_fallback = WAREHOUSE_LOCATIONS["colombo_kelaniya"]
                return {
                    "location_id": location_id,
                    "name": label,
                    "region": "Custom GPS Coordinates",
                    "lat": lat,
                    "lon": lon,
                    "fallback_precip": list(base_fallback["fallback_precip"]),
                    "fallback_temp": list(base_fallback["fallback_temp"]),
                }
            except ValueError:
                pass

    return WAREHOUSE_LOCATIONS["colombo_kelaniya"]


def _classify_risk(precip_mm: float, temp_max_c: float) -> str:
    if precip_mm >= 25.0:
        return "HEAVY_RAIN"
    if precip_mm >= 10.0:
        return "MODERATE_RAIN"
    if temp_max_c >= 33.0:
        return "HEAT_ADVISORY"
    return "NORMAL"


def _apply_trajectory_profile(days: list[dict[str, Any]], weather_profile: str) -> tuple[list[dict[str, Any]], bool]:
    """Apply realistic 14-day forecast trajectory profiles to test persistence gating."""
    if weather_profile == "live" or not weather_profile:
        return days, False

    profiles = {
        # Rained heavily today (Day 0 = 54mm), dry ahead (Days +2..+13 = 1-3mm) -> should NOT relocate umbrellas
        "rain_today_only": (
            [54.0, 6.0, 2.0, 1.5, 1.0, 0.5, 1.5, 2.0, 1.0, 0.8, 1.2, 2.5, 1.0, 0.5],
            [27.2, 29.8, 30.8, 31.2, 31.4, 31.5, 31.0, 30.8, 31.1, 31.3, 31.0, 30.7, 31.2, 31.4],
        ),
        # Dry today (Day 0-1 = 1-2mm), approaching rainy season (Days +2..+13 = 34-58mm) -> stage proactively
        "approaching_monsoon": (
            [1.5, 3.0, 26.0, 38.0, 52.0, 58.0, 44.0, 41.0, 36.0, 49.0, 54.0, 39.0, 32.0, 28.0],
            [30.8, 29.9, 28.2, 27.4, 26.7, 26.5, 27.0, 27.1, 27.3, 26.8, 26.6, 27.2, 27.5, 27.8],
        ),
        # Sustained 14-day heatwave
        "sustained_heatwave": (
            [0.0, 0.5, 0.0, 0.0, 1.0, 0.0, 0.0, 0.5, 0.0, 0.0, 1.2, 0.0, 0.0, 0.5],
            [34.2, 34.5, 34.8, 35.0, 34.7, 34.9, 35.1, 34.6, 34.4, 34.8, 34.5, 34.7, 34.9, 34.6],
        ),
        # Sustained cool wet slowdown suppressing chilled beverage/dairy turnover
        "cool_wet_slowdown": (
            [24.0, 28.0, 31.0, 29.0, 26.0, 30.0, 25.0, 22.0, 24.0, 21.0, 18.0, 16.0, 15.0, 14.0],
            [25.2, 24.8, 24.6, 24.9, 25.1, 24.7, 25.0, 25.4, 25.6, 25.8, 26.0, 26.2, 26.4, 26.5],
        ),
    }
    if weather_profile not in profiles:
        return days, False

    p_arr, t_arr = profiles[weather_profile]
    out = []
    for i, d in enumerate(days):
        pv = p_arr[i] if i < len(p_arr) else p_arr[-1]
        tv = t_arr[i] if i < len(t_arr) else t_arr[-1]
        out.append(
            {
                "date": d["date"],
                "precip_mm": round(float(pv), 1),
                "temp_max_c": round(float(tv), 1),
                "weather_flag": _classify_risk(pv, tv),
            }
        )
    return out, True


def analyze_forward_horizon(days: list[dict[str, Any]]) -> dict[str, Any]:
    """Separate Today (Day 0) from Forward Horizon (Days +1..+13) for persistence gating."""
    today = days[0] if days else {"precip_mm": 0.0, "temp_max_c": 30.0}
    forward_days = days[1:14] if len(days) > 1 else days
    days_4_14 = days[3:14] if len(days) > 3 else forward_days

    today_rain = round(float(today.get("precip_mm", 0.0)), 1)
    next_3d_rain = round(sum(float(d.get("precip_mm", 0.0)) for d in days[1:4]), 1)
    forward_rain_total = round(sum(float(d.get("precip_mm", 0.0)) for d in forward_days), 1)
    forward_4_14_rain = round(sum(float(d.get("precip_mm", 0.0)) for d in days_4_14), 1)
    forward_wet_days = sum(1 for d in forward_days if float(d.get("precip_mm", 0.0)) >= 18.0)
    forward_hot_days = sum(
        1 for d in forward_days if float(d.get("temp_max_c", 30.0)) >= 33.0 and float(d.get("precip_mm", 0.0)) < 5.0
    )
    avg_forward_temp = round(
        sum(float(d.get("temp_max_c", 30.0)) for d in forward_days) / max(1, len(forward_days)), 1
    )

    if today_rain >= 25.0 and forward_wet_days <= 2:
        regime_label = "TRANSIENT_1DAY_RAIN"
        persistence_explanation = (
            f"Rained {today_rain}mm today, but only {forward_wet_days} wet day(s) in Days +1..+13. "
            "Layout moves for rain gear are SUPPRESSED to avoid moving stock back tomorrow."
        )
    elif forward_wet_days >= 5 and today_rain < 10.0:
        regime_label = "APPROACHING_WET_SEASON"
        persistence_explanation = (
            f"Dry today ({today_rain}mm), but {forward_wet_days} heavy rain days ahead in Days +1..+13. "
            "Proactively staging umbrellas & rain gear before the season hits."
        )
    elif forward_wet_days >= 5 and avg_forward_temp <= 26.2:
        regime_label = "COOL_DAMP_SLOWDOWN"
        persistence_explanation = (
            f"Sustained cool damp outlook ({avg_forward_temp}°C, {forward_wet_days} wet days ahead). "
            "Prioritizing chilled FEFO dispatch before shelf-life expires."
        )
    elif forward_wet_days >= 5:
        regime_label = "SUSTAINED_MONSOON"
        persistence_explanation = (
            f"Sustained monsoon period ({forward_wet_days} wet days ahead, {forward_rain_total}mm). "
            "Rain-season surge bays justified over multi-day payback window."
        )
    elif forward_hot_days >= 6:
        regime_label = "SUSTAINED_HEAT"
        persistence_explanation = (
            f"Sustained dry heat ({forward_hot_days} hot days >=33°C ahead). "
            "Staging bottled water & ambient drinks; chilled dairy staged inside Cold Airlock."
        )
    else:
        regime_label = "STEADY_NORMAL"
        persistence_explanation = (
            f"Normal forward outlook ({forward_wet_days} wet days, avg {avg_forward_temp}°C). "
            "Weather-driven rack moves kept quiet unless triggered by supply/promo signals."
        )

    return {
        "today_rain_mm": today_rain,
        "next_3d_rain_mm": next_3d_rain,
        "forward_rain_total_mm": forward_rain_total,
        "forward_days_4_to_14_rain_mm": forward_4_14_rain,
        "forward_wet_days_count": forward_wet_days,
        "forward_hot_days_count": forward_hot_days,
        "avg_forward_temp_c": avg_forward_temp,
        "regime_label": regime_label,
        "persistence_explanation": persistence_explanation,
    }


_WX_API_CACHE: dict[str, tuple[float, list[dict[str, Any]], bool, str]] = {}


def fetch_location_weather(
    location_id: str = "colombo_kelaniya",
    weather_profile: str = "live",
    rain_override_mm: float | None = None,
    temp_override_c: float | None = None,
) -> dict[str, Any]:
    """Fetch 14-day Open-Meteo weather and analyze forward-horizon persistence."""
    import time

    loc = resolve_location_spec(location_id)
    days: list[dict[str, Any]] = []
    live_api = False
    source_label = "Open-Meteo Cached Regional Weather Profile"

    now_ts = time.time()
    cached = _WX_API_CACHE.get(loc["location_id"])
    if cached and (now_ts - cached[0]) < 300.0:
        days = [dict(d) for d in cached[1]]
        live_api = cached[2]
        source_label = cached[3]
    else:
        try:
            resp = httpx.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": loc["lat"],
                    "longitude": loc["lon"],
                    "daily": "precipitation_sum,temperature_2m_max",
                    "forecast_days": 14,
                    "timezone": "Asia/Colombo",
                },
                timeout=3.0,
            )
            if resp.status_code == 200:
                raw = resp.json().get("daily", {})
                dates = raw.get("time", [])
                precips = raw.get("precipitation_sum", [])
                temps = raw.get("temperature_2m_max", [])
                if dates:
                    live_api = True
                    source_label = "Live Open-Meteo 14-Day Forecast API"
                    for d_str, p_mm, t_c in zip(dates, precips, temps):
                        p_val = float(p_mm or 0.0)
                        t_val = float(t_c or 30.0)
                        days.append(
                            {
                                "date": d_str,
                                "precip_mm": round(p_val, 1),
                                "temp_max_c": round(t_val, 1),
                                "weather_flag": _classify_risk(p_val, t_val),
                            }
                        )
        except Exception:
            pass

        if not days:
            today = date.today()
            for i in range(14):
                p_val = float(loc["fallback_precip"][i])
                t_val = float(loc["fallback_temp"][i])
                days.append(
                    {
                        "date": (today + timedelta(days=i)).isoformat(),
                        "precip_mm": round(p_val, 1),
                        "temp_max_c": round(t_val, 1),
                        "weather_flag": _classify_risk(p_val, t_val),
                    }
                )
        _WX_API_CACHE[loc["location_id"]] = (now_ts, [dict(d) for d in days], live_api, source_label)

    days, profile_applied = _apply_trajectory_profile(days, weather_profile)
    is_adjusted = profile_applied or (rain_override_mm is not None or temp_override_c is not None)
    if rain_override_mm is not None or temp_override_c is not None:
        for i in range(min(7, len(days))):
            p_val = float(rain_override_mm) if rain_override_mm is not None else days[i]["precip_mm"]
            t_val = float(temp_override_c) if temp_override_c is not None else days[i]["temp_max_c"]
            days[i]["precip_mm"] = round(max(0.0, p_val), 1)
            days[i]["temp_max_c"] = round(t_val, 1)
            days[i]["weather_flag"] = _classify_risk(days[i]["precip_mm"], days[i]["temp_max_c"])

    if profile_applied:
        source_label = f"{source_label} • Profile: {weather_profile}"

    next7 = days[:7]
    horizon_analysis = analyze_forward_horizon(days)

    return {
        "location_id": loc["location_id"],
        "location_name": loc["name"],
        "region": loc["region"],
        "coordinates": f"{loc['lat']}°N, {loc['lon']}°E",
        "source": source_label,
        "weather_profile": weather_profile,
        "live_api": live_api,
        "is_adjusted": is_adjusted,
        "summary_7d": {
            "total_rain_mm": round(sum(d["precip_mm"] for d in next7), 1),
            "peak_daily_rain_mm": round(max(d["precip_mm"] for d in next7), 1),
            "avg_max_temp_c": round(sum(d["temp_max_c"] for d in next7) / max(1, len(next7)), 1),
        },
        "horizon_analysis": horizon_analysis,
        "daily_forecast": days,
    }

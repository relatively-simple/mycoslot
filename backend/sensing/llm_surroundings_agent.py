"""Hybrid Gemini + Statistical Surroundings AI Engine.

Analyzes weather horizons, live Sri Lankan news bulletins, and live selling
statistics to compute bidirectional inventory adjustments (INCREASE_ORDER,
REDUCE_INTAKE, HOLD) — including cutting umbrella intake in dry/sunny stretches
and scaling hydration or rain gear ahead of sustained shifts.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any
import httpx

from backend.sensing.news_rss_agent import FACTOR_HEALTH_DENGUE_ALERT, FACTOR_SUPPLY_PORT_DELAY


_RUNTIME_GEMINI_KEY: str | None = None
_AI_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_AI_CACHE_TTL_S = 300.0

FAMILY_FRIENDLY: dict[str, str] = {
    "RAIN_GEAR": "Umbrellas & Raincoats",
    "MOSQUITO_CARE": "Mosquito Coils & Repellents",
    "BOTTLED_WATER": "Bottled Water & Electrolytes",
    "COLD_BEVERAGES": "Chilled Drinks & Iced Tea",
    "HOT_BEVERAGES": "Tea, Coffee & Hot Malt",
    "FESTIVE_BISCUITS": "Biscuits & Confectionery",
    "DRY_RATIONS": "Rice, Lentils & Dry Staples",
    "INSTANT_NOODLES": "Instant Noodles & Soups",
    "CHILLED_DAIRY": "Fresh Milk, Curd & Dairy",
    "FRESH_PRODUCE": "Fresh Produce & Greens",
    "COOLING_APPLIANCES": "Fans & Cooling Appliances",
    "SUN_AND_SKIN_CARE": "Sunscreen, Talcum & ORS",
    "COLD_AND_FLU_OTC": "Samahan, Balms & Cold OTC",
    "SCHOOL_STATIONERY": "School Books & Stationery",
    "LAUNDRY_AND_CLEANING": "Detergents & Disinfectants",
    "COOKING_OILS_SPICES": "Coconut Oil & Spices",
    "FROZEN_MEATS_SEAFOOD": "Frozen Meats & Ice Cream",
    "BABY_CARE": "Diapers & Infant Formula",
    "PERSONAL_HYGIENE": "Soap, Shampoo & Hygiene",
    "PACKAGING_AND_HARDWARE": "Emergency Torches & Tape",
}


def set_gemini_api_key(key: str) -> dict[str, Any]:
    global _RUNTIME_GEMINI_KEY
    clean = (key or "").strip()
    _RUNTIME_GEMINI_KEY = clean if clean else None
    _AI_CACHE.clear()
    return get_ai_engine_status()


def get_effective_gemini_key() -> str | None:
    return _RUNTIME_GEMINI_KEY or (os.getenv("GEMINI_API_KEY") or "").strip() or None


def _get_effective_key() -> str | None:
    return get_effective_gemini_key()


def get_ai_engine_status() -> dict[str, Any]:
    key = get_effective_gemini_key()
    return {
        "gemini_configured": bool(key),
        "mode": "HYBRID_GEMINI" if key else "STATISTICAL_LOCAL",
        "mode_label": (
            "Hybrid AI (Gemini 2.0 + Statistical ML)"
            if key
            else "Statistical ML + Seasonal Rules (Ready)"
        ),
    }


def _build_deterministic_brief(
    weather_summary: dict[str, Any],
    horizon_analysis: dict[str, Any],
    news_signals: list[dict[str, Any]],
    family_forecasts: dict[str, dict[str, Any]],
    top_skus: list[dict[str, Any]],
) -> dict[str, Any]:
    wet_days = int(horizon_analysis.get("forward_wet_days_count", 0))
    hot_days = int(horizon_analysis.get("forward_hot_days_count", 0))
    avg_temp = float(horizon_analysis.get("avg_forward_temp_c", 30.0))
    avg_rain = float(horizon_analysis.get("forward_rain_total_mm", 0.0)) / 13.0

    adjustments: list[dict[str, Any]] = []

    def _add_adj(fam: str, action: str, mult: float, reason: str) -> None:
        pct = round((mult - 1.0) * 100)
        adjustments.append(
            {
                "family": fam,
                "label": FAMILY_FRIENDLY.get(fam, fam),
                "action": action,
                "multiplier": round(mult, 2),
                "delta_pct": pct,
                "reason": reason,
            }
        )

    is_dry_or_sunny = hot_days >= 3 or (wet_days == 0 and avg_rain < 3.5)
    is_wet_season = wet_days >= 4

    if is_dry_or_sunny:
        rain_fc = family_forecasts.get("RAIN_GEAR", {})
        rain_mult = min(0.55, float(rain_fc.get("surge_ratio", 0.48)))
        _add_adj(
            "RAIN_GEAR",
            "REDUCE_INTAKE",
            rain_mult,
            "Sunny dry stretch ahead — reduce umbrella & raincoat intake to free front bays.",
        )
        if hot_days >= 3:
            _add_adj(
                "COLD_AND_FLU_OTC",
                "REDUCE_INTAKE",
                min(0.70, float(family_forecasts.get("COLD_AND_FLU_OTC", {}).get("surge_ratio", 0.66))),
                "Warm dry days slow herbal balm & cold-remedy turnover — trim orders.",
            )
            _add_adj(
                "HOT_BEVERAGES",
                "REDUCE_INTAKE",
                min(0.80, float(family_forecasts.get("HOT_BEVERAGES", {}).get("surge_ratio", 0.75))),
                "Warm daytime forecast — trim hot tea & coffee restock.",
            )
            _add_adj(
                "PACKAGING_AND_HARDWARE",
                "REDUCE_INTAKE",
                min(0.82, float(family_forecasts.get("PACKAGING_AND_HARDWARE", {}).get("surge_ratio", 0.80))),
                "Clear forecast lowers emergency lantern & waterproof tape demand.",
            )
            _add_adj(
                "COOLING_APPLIANCES",
                "INCREASE_ORDER",
                max(1.45, float(family_forecasts.get("COOLING_APPLIANCES", {}).get("surge_ratio", 1.52))),
                f"Sustained {hot_days} hot days — boost pedestal & rechargeable fan stock.",
            )
            _add_adj(
                "SUN_AND_SKIN_CARE",
                "INCREASE_ORDER",
                max(1.40, float(family_forecasts.get("SUN_AND_SKIN_CARE", {}).get("surge_ratio", 1.46))),
                "High UV & heat lifts sunscreen, prickly-heat powder, and ORS demand.",
            )
            _add_adj(
                "BOTTLED_WATER",
                "INCREASE_ORDER",
                max(1.30, float(family_forecasts.get("BOTTLED_WATER", {}).get("surge_ratio", 1.35))),
                f"Sustained {hot_days} hot days ahead — boost hydration stock & front staging.",
            )
            _add_adj(
                "CHILLED_DAIRY",
                "INCREASE_ORDER",
                max(1.25, float(family_forecasts.get("CHILLED_DAIRY", {}).get("surge_ratio", 1.32))),
                "Warm weather increases fresh milk, curd & chilled yoghurt velocity.",
            )
            _add_adj(
                "COLD_BEVERAGES",
                "INCREASE_ORDER",
                max(1.28, float(family_forecasts.get("COLD_BEVERAGES", {}).get("surge_ratio", 1.32))),
                "High temperature drives chilled drinks & ice-cream turnover.",
            )

    if is_wet_season:
        _add_adj(
            "RAIN_GEAR",
            "INCREASE_ORDER",
            max(1.45, float(family_forecasts.get("RAIN_GEAR", {}).get("surge_ratio", 1.55))),
            f"Multi-day rain ahead ({wet_days} wet days) — stage umbrellas & raincoats upfront.",
        )
        _add_adj(
            "COLD_AND_FLU_OTC",
            "INCREASE_ORDER",
            max(1.32, float(family_forecasts.get("COLD_AND_FLU_OTC", {}).get("surge_ratio", 1.42))),
            "Cool wet monsoon elevates Samahan, Vitamin C & herbal balm sales.",
        )
        _add_adj(
            "MOSQUITO_CARE",
            "INCREASE_ORDER",
            max(1.25, float(family_forecasts.get("MOSQUITO_CARE", {}).get("surge_ratio", 1.32))),
            "Persistent moisture elevates repellent & coil demand.",
        )
        _add_adj(
            "LAUNDRY_AND_CLEANING",
            "INCREASE_ORDER",
            max(1.22, float(family_forecasts.get("LAUNDRY_AND_CLEANING", {}).get("surge_ratio", 1.28))),
            "Humid wet weeks increase disinfectant & anti-mold cleaner orders.",
        )
        _add_adj(
            "PACKAGING_AND_HARDWARE",
            "INCREASE_ORDER",
            max(1.28, float(family_forecasts.get("PACKAGING_AND_HARDWARE", {}).get("surge_ratio", 1.35))),
            "Storm outlook raises emergency lantern, battery & waterproof tape demand.",
        )
        _add_adj(
            "COOLING_APPLIANCES",
            "REDUCE_INTAKE",
            min(0.58, float(family_forecasts.get("COOLING_APPLIANCES", {}).get("surge_ratio", 0.54))),
            "Cool rainy weather slows fan & cooler purchases — pause excess orders.",
        )
        _add_adj(
            "SUN_AND_SKIN_CARE",
            "REDUCE_INTAKE",
            min(0.58, float(family_forecasts.get("SUN_AND_SKIN_CARE", {}).get("surge_ratio", 0.54))),
            "Overcast wet days sharply lower sunscreen & cooling talcum turnover.",
        )
        if avg_temp <= 26.8:
            _add_adj(
                "COLD_BEVERAGES",
                "REDUCE_INTAKE",
                min(0.68, float(family_forecasts.get("COLD_BEVERAGES", {}).get("surge_ratio", 0.62))),
                "Cool damp days slow cold beverage velocity — cut chilled restock.",
            )

    # Calendar / School term / Festive adjustments present in family_forecasts
    for cal_fam, label_hint in [
        ("SCHOOL_STATIONERY", "Back-to-School term demand shift."),
        ("COOKING_OILS_SPICES", "Festive & household cooking cycle lift."),
        ("FESTIVE_BISCUITS", "Holiday / Poya gift-pack surge."),
    ]:
        fc = family_forecasts.get(cal_fam)
        if fc and not any(a["family"] == cal_fam for a in adjustments):
            sr = float(fc.get("surge_ratio", 1.0))
            if sr >= 1.25:
                _add_adj(cal_fam, "INCREASE_ORDER", sr, fc.get("driver_reason", label_hint))
            elif sr <= 0.78:
                _add_adj(cal_fam, "REDUCE_INTAKE", sr, fc.get("driver_reason", label_hint))

    for sig in news_signals:
        ftype = sig.get("factor_type", "")
        if ftype == FACTOR_SUPPLY_PORT_DELAY and not any(a["family"] == "DRY_RATIONS" for a in adjustments):
            _add_adj(
                "DRY_RATIONS",
                "INCREASE_ORDER",
                1.25,
                f"Supply buffer added for local port bulletin: {sig.get('headline', '')[:60]}",
            )
        elif ftype == FACTOR_HEALTH_DENGUE_ALERT and not any(a["family"] == "MOSQUITO_CARE" for a in adjustments):
            _add_adj(
                "MOSQUITO_CARE",
                "INCREASE_ORDER",
                1.30,
                "Health bulletin signals elevated mosquito-care turnover.",
            )

    if not adjustments:
        _add_adj(
            "DRY_RATIONS",
            "HOLD",
            1.0,
            "Stable Sri Lankan demand window — reorder only as stock hits safety cover.",
        )

    seen_prefixes: list[str] = []
    for s in top_skus:
        nm = str(s.get("sku_name", "")).strip()
        if nm:
            base = nm.split("#")[0].strip()
            if base not in [x.split("#")[0].strip() for x in seen_prefixes]:
                seen_prefixes.append(nm[:34])
        if len(seen_prefixes) >= 2:
            break
    top_names = ", ".join(seen_prefixes)
    inc_cnt = sum(1 for a in adjustments if a["action"] == "INCREASE_ORDER")
    dec_cnt = sum(1 for a in adjustments if a["action"] == "REDUCE_INTAKE")

    if is_dry_or_sunny:
        brief = (
            f"Dry sunny stretch ahead ({wet_days} wet / {hot_days} hot days, avg {avg_temp:.1f}°C): "
            f"recommending {dec_cnt} intake cut(s) including umbrellas, and {inc_cnt} fast-mover boost(s)."
        )
    elif is_wet_season:
        brief = (
            f"Sustained wet pattern ({wet_days} wet days ahead): "
            f"staging rain & mosquito essentials near Dispatch while cutting slow cool-weather categories."
        )
    else:
        brief = (
            f"Balanced weather & news outlook; arranging front shelves around top sellers"
            + (f" ({top_names})." if top_names else ".")
        )

    return {
        **get_ai_engine_status(),
        "executive_brief": brief,
        "intake_adjustments": adjustments,
        "news_factors_considered": len(news_signals),
    }


def _call_gemini_refine(
    api_key: str,
    baseline: dict[str, Any],
    horizon_analysis: dict[str, Any],
    news_signals: list[dict[str, Any]],
    top_skus: list[dict[str, Any]],
) -> dict[str, Any] | None:
    prompt_obj = {
        "task": "Summarize warehouse stocking & intake strategy in JSON.",
        "weather_horizon": {
            "regime": horizon_analysis.get("regime_label"),
            "wet_days_next_13": horizon_analysis.get("forward_wet_days_count"),
            "hot_days_next_13": horizon_analysis.get("forward_hot_days_count"),
            "avg_temp_c": horizon_analysis.get("avg_forward_temp_c"),
        },
        "active_local_news": [s.get("headline", "")[:90] for s in news_signals[:4]],
        "top_selling_skus": [
            {"name": s.get("sku_name"), "family": s.get("family"), "daily_vel": s.get("base_daily_demand")}
            for s in top_skus[:5]
        ],
        "statistical_baseline_adjustments": baseline["intake_adjustments"],
        "output_schema": {
            "executive_brief": "2 concise practical sentences for warehouse manager",
            "intake_adjustments": [
                {
                    "family": "FAMILY_CODE",
                    "action": "INCREASE_ORDER | REDUCE_INTAKE | HOLD",
                    "multiplier": 1.0,
                    "reason": "short practical reason",
                }
            ],
        },
    }
    payload = {
        "contents": [{"parts": [{"text": json.dumps(prompt_obj)}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2,
            "maxOutputTokens": 450,
        },
    }
    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    resp = httpx.post(
        url,
        json=payload,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        timeout=8.0,
    )
    resp.raise_for_status()
    raw = resp.json()
    text = raw["candidates"][0]["content"]["parts"][0]["text"]
    parsed = json.loads(text)
    if not isinstance(parsed, dict) or "executive_brief" not in parsed:
        return None
    merged_adj = []
    for item in parsed.get("intake_adjustments", []):
        fam = str(item.get("family", "")).upper()
        if fam not in FAMILY_FRIENDLY:
            continue
        act = str(item.get("action", "HOLD")).upper()
        if act not in {"INCREASE_ORDER", "REDUCE_INTAKE", "HOLD"}:
            act = "HOLD"
        mult = max(0.30, min(2.20, float(item.get("multiplier", 1.0))))
        merged_adj.append(
            {
                "family": fam,
                "label": FAMILY_FRIENDLY[fam],
                "action": act,
                "multiplier": round(mult, 2),
                "delta_pct": round((mult - 1.0) * 100),
                "reason": str(item.get("reason", ""))[:140],
            }
        )
    return {
        "executive_brief": str(parsed["executive_brief"])[:280],
        "intake_adjustments": merged_adj or baseline["intake_adjustments"],
    }


def analyze_surroundings_hybrid(
    weather_summary: dict[str, Any],
    horizon_analysis: dict[str, Any],
    news_signals: list[dict[str, Any]],
    family_forecasts: dict[str, dict[str, Any]],
    top_skus: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute Hybrid Gemini + Statistical Surroundings AI insights & bidirectional adjustments."""
    baseline = _build_deterministic_brief(
        weather_summary=weather_summary,
        horizon_analysis=horizon_analysis,
        news_signals=news_signals,
        family_forecasts=family_forecasts,
        top_skus=top_skus,
    )
    api_key = _get_effective_key()
    if not api_key:
        return baseline

    cache_payload = json.dumps(
        {
            "regime": horizon_analysis.get("regime_label"),
            "wet": horizon_analysis.get("forward_wet_days_count"),
            "hot": horizon_analysis.get("forward_hot_days_count"),
            "news": [s.get("signal_id") for s in news_signals],
        },
        sort_keys=True,
    )
    cache_key = hashlib.md5(cache_payload.encode("utf-8")).hexdigest()
    now = time.time()
    cached = _AI_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _AI_CACHE_TTL_S:
        return {**baseline, **cached[1], **get_ai_engine_status()}

    try:
        gemini_out = _call_gemini_refine(
            api_key=api_key,
            baseline=baseline,
            horizon_analysis=horizon_analysis,
            news_signals=news_signals,
            top_skus=top_skus,
        )
        if gemini_out:
            _AI_CACHE[cache_key] = (now, gemini_out)
            return {**baseline, **gemini_out, **get_ai_engine_status()}
    except Exception:
        pass

    return baseline

"""Unified Live Multi-Factor AI Warehouse Layout, Stocking & Trip Planner.

Reads active painted 20x16 factory layout and live SKU stock from SQLite,
combines 14-day Open-Meteo weather (with Forward-Horizon Persistence Gating)
and live Sri Lankan News RSS signals, optimizes bay placements along real A*
paths, and auto-calculates Fast-Selling Products & Expected Stock to Buy.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import math
from typing import Any
import numpy as np

from backend.db.database import (
    get_active_layout,
    get_inventory_records,
    get_recent_family_dispatch_totals,
    get_recent_scans,
    sync_recommendations,
)
from backend.ingestion.hygiene import compute_c_error
from backend.sensing.colombo_live import fetch_location_weather
from backend.sensing.forecaster import (
    DEFAULT_FAMILY_LAGS,
    FAMILY_CODES,
    forecast_cold_start_sku,
    predict_live_family_forecasts,
)
from backend.sensing.llm_surroundings_agent import FAMILY_FRIENDLY, analyze_surroundings_hybrid
from backend.sensing.news_rss_agent import FACTOR_MONSOON_ONSET, fetch_live_sri_lanka_news
from backend.sensing.shock_agent import parse_shock_text
from backend.simulator.grid import RCV_COORDS
from backend.simulator.grid_pathfinder import (
    DIR_DELTAS,
    extract_layout_features,
    find_forklift_path,
    rc_to_xy,
    reverse_walkable_distances_m,
    xy_to_rc,
)
from backend.simulator.routing import WALK_SPEED_MPS
from backend.solver.metabolic_milp import CandidateSKU, solve_metabolic_gate
from backend.solver.perishable_fefo import evaluate_perishables_and_reorders
from backend.solver.trip_optimizer import build_efficient_trip_plan


USD_TO_LKR = 300.0

ERGONOMIC_TIER_BY_FAMILY: dict[str, str] = {
    "BOTTLED_WATER": "HEAVY_BASE",
    "DRY_RATIONS": "HEAVY_BASE",
    "COLD_BEVERAGES": "HEAVY_BASE",
    "COOKING_OILS_SPICES": "HEAVY_BASE",
    "COOLING_APPLIANCES": "HEAVY_BASE",
    "LAUNDRY_AND_CLEANING": "HEAVY_BASE",
    "PACKAGING_AND_HARDWARE": "HEAVY_BASE",
    "RAIN_GEAR": "STANDARD_MID",
    "MOSQUITO_CARE": "STANDARD_MID",
    "CHILLED_DAIRY": "STANDARD_MID",
    "FROZEN_MEATS_SEAFOOD": "STANDARD_MID",
    "BABY_CARE": "STANDARD_MID",
    "PERSONAL_HYGIENE": "STANDARD_MID",
    "SCHOOL_STATIONERY": "STANDARD_MID",
    "FESTIVE_BISCUITS": "FRAGILE_TOP",
    "INSTANT_NOODLES": "FRAGILE_TOP",
    "HOT_BEVERAGES": "FRAGILE_TOP",
    "FRESH_PRODUCE": "FRAGILE_TOP",
    "SUN_AND_SKIN_CARE": "FRAGILE_TOP",
    "COLD_AND_FLU_OTC": "FRAGILE_TOP",
}

CO_PICK_GROUP_BY_FAMILY: dict[str, str] = {
    "RAIN_GEAR": "Monsoon & Emergency",
    "MOSQUITO_CARE": "Monsoon & Emergency",
    "COLD_AND_FLU_OTC": "Monsoon & Emergency",
    "PACKAGING_AND_HARDWARE": "Monsoon & Emergency",
    "HOT_BEVERAGES": "Tea, Biscuits & Quick Meals",
    "FESTIVE_BISCUITS": "Tea, Biscuits & Quick Meals",
    "INSTANT_NOODLES": "Tea, Biscuits & Quick Meals",
    "BOTTLED_WATER": "Hydration, Cooling & Sun",
    "COLD_BEVERAGES": "Hydration, Cooling & Sun",
    "COOLING_APPLIANCES": "Hydration, Cooling & Sun",
    "SUN_AND_SKIN_CARE": "Hydration, Cooling & Sun",
    "DRY_RATIONS": "Pantry & Home Staples",
    "COOKING_OILS_SPICES": "Pantry & Home Staples",
    "LAUNDRY_AND_CLEANING": "Pantry & Home Staples",
    "BABY_CARE": "Family & Personal Care",
    "PERSONAL_HYGIENE": "Family & Personal Care",
    "SCHOOL_STATIONERY": "School & Seasonal",
    "CHILLED_DAIRY": "Cold Chain",
    "FRESH_PRODUCE": "Cold Chain",
    "FROZEN_MEATS_SEAFOOD": "Cold Chain",
}


def generate_live_warehouse_plan(
    location_id: str | None = None,
    weather_profile: str = "live",
    rain_override_mm: float | None = None,
    temp_override_c: float | None = None,
    festival_promo_active: bool = False,
    b2b_promo_families: list[str] | None = None,
    active_signal_ids: list[str] | None = None,
    port_delay_active: bool = False,
    operational_note: str = "",
    max_rearrangements: int = 8,
    min_payback_days: int = 4,
    c_labor_usd: float = 15.0,
    c_move_usd: float = 3.0,
    tau_usd: float = 4.0,
    hygiene_summary: dict[str, Any] | None = None,
    flow_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run live multi-factor AI forecasting, painted-grid A* MILP, fast-seller & reorder math."""
    # 1. Read active painted layout, 1-sided/2-sided shelf metadata & live inventory from SQLite
    layout_data = get_active_layout()
    grid = layout_data["grid"]
    shelf_meta = layout_data.get("shelf_meta", {})
    eff_location = location_id or layout_data["location_id"] or "colombo_kelaniya"
    grid_feats = extract_layout_features(grid, shelf_meta=shelf_meta)
    shelf_model = grid_feats["shelf_model"]

    surge_shelves = grid_feats["surge_shelf_rcs"]
    back_shelves = grid_feats["back_shelf_rcs"] or surge_shelves
    cold_shelves = grid_feats["cold_storage_rcs"] or [(4, 4)]
    rcv_rc = grid_feats["dock_in_rcs"][0] if grid_feats["dock_in_rcs"] else xy_to_rc(*RCV_COORDS)
    dsp_rc = grid_feats["dock_out_rcs"][0]

    # 2 & 3. Concurrently fetch 14-day weather and live Sri Lankan RSS news signals
    with ThreadPoolExecutor(max_workers=2) as pool:
        wx_fut = pool.submit(
            fetch_location_weather,
            location_id=eff_location,
            weather_profile=weather_profile,
            rain_override_mm=rain_override_mm,
            temp_override_c=temp_override_c,
        )
        news_fut = pool.submit(fetch_live_sri_lanka_news)
        wx = wx_fut.result()
        news_feed = news_fut.result()

    horizon_analysis = wx["horizon_analysis"]
    all_signals = news_feed["signals"]
    if active_signal_ids is None:
        active_news = [s for s in all_signals if s.get("active_by_default", False)]
        if horizon_analysis["regime_label"] in {"APPROACHING_WET_SEASON", "SUSTAINED_MONSOON"}:
            active_news = [
                s for s in all_signals
                if s.get("active_by_default", False) or s["factor_type"] == FACTOR_MONSOON_ONSET
            ]
    else:
        id_set = set(active_signal_ids)
        active_news = [s for s in all_signals if s["signal_id"] in id_set]

    extra_lead_days = 2 if (port_delay_active or any(s.get("lead_time_buffer_days", 0) > 0 for s in active_news)) else 0

    # 4. Parse optional free-text operational note
    parsed_note = None
    shock_direction = "NEUTRAL"
    shock_families: list[str] = []
    shock_conf = 0.0
    if operational_note.strip():
        parsed = parse_shock_text(
            headline=operational_note.strip(),
            body_text=operational_note.strip(),
            source_url="internal://operations-bulletin",
            shock_id="OP-LIVE-NOTE",
        )
        parsed_note = parsed.model_dump()
        shock_direction = parsed.direction
        shock_families = parsed.affected_families
        shock_conf = parsed.calibrated_confidence_p

    # 5. Load live SQLite inventory + scan history + uploaded flow CSV lags so LightGBM sees real demand
    sku_records = get_inventory_records()
    fam_vel_stats: dict[str, list[float]] = {}
    fam_out_today: dict[str, float] = {}
    for rec in sku_records:
        fam_vel_stats.setdefault(rec["family"], []).append(
            float(rec["base_daily_demand"]) + float(rec.get("scanned_out_today", 0)) * 0.25
        )
        fam_out_today[rec["family"]] = fam_out_today.get(rec["family"], 0.0) + float(
            rec.get("scanned_out_today", 0)
        )
    recent_scan_days = get_recent_family_dispatch_totals(days=14)
    csv_family_lags = (flow_summary or {}).get("family_lags") or {}

    live_family_lags: dict[str, dict[str, float]] = {}
    for fam, defaults in DEFAULT_FAMILY_LAGS.items():
        if fam in csv_family_lags and float(csv_family_lags[fam].get("roll_mean_7", 0.0)) > 0:
            raw_lags = csv_family_lags[fam]
            out_today = fam_out_today.get(fam, 0.0)
            live_family_lags[fam] = {
                "lag_1": round(max(1.0, float(raw_lags["lag_1"]) + out_today * 0.25), 1),
                "lag_7": round(max(1.0, float(raw_lags["lag_7"])), 1),
                "lag_14": round(max(1.0, float(raw_lags["lag_14"])), 1),
                "roll_mean_7": round(max(1.0, float(raw_lags["roll_mean_7"]) + out_today * 0.05), 1),
                "roll_std_14": round(max(1.0, float(raw_lags["roll_std_14"])), 1),
            }
            continue
        vels = fam_vel_stats.get(fam)
        if vels:
            mean_vel = max(1.0, float(np.mean(vels)))
            scan_hist = recent_scan_days.get(fam, [])
            scan_lift = (float(np.mean(scan_hist)) * 0.04) if scan_hist else 0.0
            # Scale LightGBM's category lags smoothly using live SQLite velocity + recent QR dispatches
            scale = max(0.55, min(2.2, (mean_vel + scan_lift) / 30.0))
            live_family_lags[fam] = {
                "lag_1": round(defaults["lag_1"] * scale + fam_out_today.get(fam, 0.0) * 0.25, 1),
                "lag_7": round(defaults["lag_7"] * scale, 1),
                "lag_14": round(defaults["lag_14"] * scale, 1),
                "roll_mean_7": round(defaults["roll_mean_7"] * scale, 1),
                "roll_std_14": round(defaults["roll_std_14"] * scale, 1),
            }
        else:
            live_family_lags[fam] = defaults

    # Live LightGBM Quantile inference over FORWARD horizon using SQLite-derived trailing lags
    fam_forecasts = predict_live_family_forecasts(
        daily_weather=wx["daily_forecast"],
        horizon_analysis=horizon_analysis,
        festival_active=festival_promo_active,
        b2b_promo_families=b2b_promo_families,
        active_news_signals=active_news,
        shock_direction=shock_direction,
        shock_families=shock_families,
        shock_confidence=shock_conf,
        min_payback_days=min_payback_days,
        live_family_lags=live_family_lags,
    )

    # 6. Project SKUs cleanly onto user's painted SHELF / COLD_STORAGE cells
    quarantined_set: set[str] = set()
    if hygiene_summary:
        quarantined_set = set(hygiene_summary.get("quarantined_skus", []))

    for idx_r, r in enumerate(sku_records):
        if r["zone"] == "COLD_PERISHABLE" or r["temp_zone"] == "CHILLED":
            c_rc = cold_shelves[idx_r % len(cold_shelves)]
            cx, cy = rc_to_xy(*c_rc)
            r["grid_rc"] = c_rc
            r["x"], r["y"] = cx, cy
        elif r["zone"] == "STATIC_FAST_A" and surge_shelves:
            s_rc = surge_shelves[idx_r % len(surge_shelves)]
            sx, sy = rc_to_xy(*s_rc)
            r["grid_rc"] = s_rc
            r["x"], r["y"] = sx, sy
        else:
            b_rc = back_shelves[idx_r % len(back_shelves)]
            bx, by = rc_to_xy(*b_rc)
            r["grid_rc"] = b_rc
            r["x"], r["y"] = bx, by
            r["aisle_id"] = max(1, b_rc[1] // 2)

    sku_map = {r["sku_id"]: r for r in sku_records}

    # Rank SKUs by live Selling Statistics (ABC velocity) so floor arrangement follows sales
    velocities = sorted(
        [float(r["base_daily_demand"]) + float(r.get("scanned_out_today", 0)) * 0.5 for r in sku_records],
        reverse=True,
    )
    a_cutoff = velocities[max(0, int(len(velocities) * 0.20) - 1)] if velocities else 20.0
    b_cutoff = velocities[max(0, int(len(velocities) * 0.50) - 1)] if velocities else 8.0
    for r in sku_records:
        vel = float(r["base_daily_demand"]) + float(r.get("scanned_out_today", 0)) * 0.5
        r["abc_class"] = "A" if vel >= a_cutoff else ("B" if vel >= b_cutoff else "C")

    # 7. Persistence-Gated Candidate Selection using real A* distance to user's Dispatch Dock
    scored_candidates: list[tuple[float, dict[str, Any]]] = []
    suppressed_transient_skus: list[dict[str, Any]] = []

    for r in sku_records:
        fam_info = fam_forecasts.get(r["family"])
        if not fam_info:
            continue
        if r["zone"] in {"STATIC_BC_CORE", "COLD_PERISHABLE"}:
            abc_bonus = 1.25 if r["abc_class"] == "A" else (1.08 if r["abc_class"] == "B" else 1.0)
            if fam_info["relocation_eligible"] or (r.get("scanned_out_today", 0) >= 6):
                # Include live QR outflow boost & ABC selling-stat multiplier
                effective_vel = float(r["base_daily_demand"]) + float(r.get("scanned_out_today", 0)) * 0.5
                priority_score = float(fam_info["surge_ratio"]) * effective_vel * abc_bonus * (float(r["x"]) / 40.0)
                scored_candidates.append((priority_score, r))
            elif horizon_analysis["regime_label"] == "TRANSIENT_1DAY_RAIN" and r["family"] == "RAIN_GEAR" and len(suppressed_transient_skus) < 6:
                suppressed_transient_skus.append(
                    {
                        "sku_id": r["sku_id"],
                        "sku_name": r["sku_name"],
                        "family": r["family"],
                        "source_bin": r["bin_id"],
                        "reason": f"Today's rain ({horizon_analysis['today_rain_mm']}mm) is transient; only {horizon_analysis['forward_wet_days_count']} wet day(s) in Days +1..+13 (< {min_payback_days}d payback).",
                    }
                )

    scored_candidates.sort(key=lambda pair: -pair[0])
    top_pool = [r for _, r in scored_candidates[:40]]

    # Precompute A* distance savings using single-pass reverse BFS from Dispatch
    ref_surge_rc = surge_shelves[0] if surge_shelves else dsp_rc
    _, surge_to_dsp_m, _ = find_forklift_path(grid, ref_surge_rc, dsp_rc, shelf_meta=shelf_meta)
    dsp_dist_map = reverse_walkable_distances_m(grid, dsp_rc)
    shelf_info_map = shelf_model["shelves"]

    candidates: list[CandidateSKU] = []
    for idx, r in enumerate(top_pool):
        fam_info = fam_forecasts[r["family"]]
        surge_ratio = float(fam_info["surge_ratio"])
        p_i = float(fam_info["confidence_p"])
        horizon_scale = min(1.5, max(0.8, float(fam_info["sustained_future_days"]) / 6.0))
        pred_waves_w = max(2.0, float(r["base_daily_demand"]) * surge_ratio * 1.15 * horizon_scale)

        grc = r["grid_rc"]
        s_info = shelf_info_map.get(f"{grc[0]},{grc[1]}", {})
        back_to_dsp_m: float | None = None
        for side in s_info.get("open_sides", []) or []:
            dr, dc = DIR_DELTAS.get(side, (0, 0))
            nbr = (grc[0] + dr, grc[1] + dc)
            if nbr in dsp_dist_map:
                cand_m = dsp_dist_map[nbr] + 5.0
                if back_to_dsp_m is None or cand_m < back_to_dsp_m:
                    back_to_dsp_m = cand_m
        if back_to_dsp_m is None:
            _, back_to_dsp_m, _ = find_forklift_path(grid, grc, dsp_rc, shelf_meta=shelf_meta)
        marginal_m_saved = max(0.0, (2.0 * back_to_dsp_m - 2.0 * surge_to_dsp_m) * 0.62)
        delta_t = round(((marginal_m_saved / WALK_SPEED_MPS) * pred_waves_w) / 3600.0, 4)

        is_quarantined = (r["sku_id"] in quarantined_set) or (float(r["scan_error_rate"]) > 0.20)
        c_err = compute_c_error(
            float(r["scan_error_rate"]),
            pallet_case_pack=int(r["pallet_case_pack"]),
            unit_value_usd=float(r["unit_value_usd"]),
        )
        if is_quarantined:
            c_err = max(c_err, 6.5)

        has_asn = (idx % 3 == 0) and (surge_ratio >= 1.20)
        candidates.append(
            CandidateSKU(
                sku_id=r["sku_id"],
                sku_name=r["sku_name"],
                family=r["family"],
                zone=r["zone"],
                temp_zone=r["temp_zone"],
                bin_id=r["bin_id"],
                aisle_id=int(r["aisle_id"]),
                x=float(r["x"]),
                y=float(r["y"]),
                p_i=p_i,
                delta_t_pick_hours=delta_t,
                has_arriving_asn=has_asn,
                c_error=c_err,
                quarantined=is_quarantined,
                already_in_surge=False,
                predicted_daily_demand=round(float(r["base_daily_demand"]) * surge_ratio, 2),
                pallet_case_pack=int(r["pallet_case_pack"]),
            )
        )

    milp_res = solve_metabolic_gate(
        candidates=candidates,
        occupied_bays=[],
        c_labor=c_labor_usd,
        tau=tau_usd,
        c_move_tier2=c_move_usd,
        max_moves_per_shift=max_rearrangements,
        surge_capacity_bays=max(1, len(surge_shelves)),
    )

    # 8. Map approved moves onto user's painted Surge Shelves with Ergonomic Weight & Co-Pick ordering
    n_surge = max(1, len(surge_shelves))
    used_surge_indices: set[int] = set()

    def _alloc_surge_cell(ergo_tier: str) -> tuple[str, tuple[int, int]]:
        if ergo_tier == "HEAVY_BASE":
            order = list(range(0, n_surge))
        elif ergo_tier == "FRAGILE_TOP":
            order = list(range(n_surge - 1, -1, -1))
        else:
            mid = n_surge // 2
            order = sorted(range(n_surge), key=lambda i: abs(i - mid))
        for idx_s in order:
            if idx_s not in used_surge_indices:
                used_surge_indices.add(idx_s)
                rc = surge_shelves[idx_s] if surge_shelves else (10, 4)
                return f"SURGE-{idx_s + 1:02d} ({rc[0]},{rc[1]})", rc
        rc = surge_shelves[0] if surge_shelves else (10, 4)
        return f"SURGE-01 ({rc[0]},{rc[1]})", rc

    raw_approved = sorted(
        milp_res["tier1_moves"] + milp_res["tier2_moves"],
        key=lambda m: (
            CO_PICK_GROUP_BY_FAMILY.get(m["family"], "Z"),
            {"HEAVY_BASE": 0, "STANDARD_MID": 1, "FRAGILE_TOP": 2}.get(
                ERGONOMIC_TIER_BY_FAMILY.get(m["family"], "STANDARD_MID"), 1
            ),
        ),
    )

    tier1_inbound: list[dict[str, Any]] = []
    tier2_pulls: list[dict[str, Any]] = []
    surge_sku_map: dict[str, tuple[float, float]] = {}

    for mv in raw_approved:
        if len(used_surge_indices) >= len(surge_shelves):
            break
        ergo_tier = ERGONOMIC_TIER_BY_FAMILY.get(mv["family"], "STANDARD_MID")
        co_pick = CO_PICK_GROUP_BY_FAMILY.get(mv["family"], "General")
        bay_label, bay_rc = _alloc_surge_cell(ergo_tier)
        tx, ty = rc_to_xy(*bay_rc)
        src = sku_map[mv["sku_id"]]
        fam_info = fam_forecasts[mv["family"]]
        is_t1 = mv["decision"] == "APPROVED_TIER1_INBOUND"
        start_rc = rcv_rc if is_t1 else src["grid_rc"]
        move_pts, _, _ = find_forklift_path(grid, start_rc, bay_rc, shelf_meta=shelf_meta)
        start_lbl = "RCV Dock" if is_t1 else src["bin_id"]
        move_waypoints = [
            {
                "x": px,
                "y": py,
                "label": start_lbl if idx_pt == 0 else (bay_label if idx_pt == len(move_pts) - 1 else ""),
            }
            for idx_pt, (px, py) in enumerate(move_pts)
        ]

        enriched = dict(mv)
        enriched["target_surge_bay"] = bay_label
        enriched["target_x"] = tx
        enriched["target_y"] = ty
        enriched["from_x"] = float(move_pts[0][0]) if is_t1 and move_pts else float(src["x"])
        enriched["from_y"] = float(move_pts[0][1]) if is_t1 and move_pts else float(src["y"])
        enriched["waypoints"] = move_waypoints
        enriched["weather_driver"] = fam_info["driver_reason"]
        enriched["sustained_future_days"] = fam_info["sustained_future_days"]
        enriched["ergonomic_tier"] = ergo_tier
        enriched["co_pick_group"] = co_pick
        enriched["predicted_7d_units"] = round(float(src["base_daily_demand"]) * float(fam_info["surge_ratio"]) * 7.0, 0)
        surge_sku_map[mv["sku_id"]] = (tx, ty)

        if is_t1:
            tier1_inbound.append(enriched)
        else:
            tier2_pulls.append(enriched)

    # 9. Auto-Calculate Fast-Selling Products & Expected Stock to Buy (SQLite + Surroundings AI)
    perish_input = []
    fast_selling_products: list[dict[str, Any]] = []
    overall_dir = "DOWNWARD" if horizon_analysis["regime_label"] == "COOL_DAMP_SLOWDOWN" else shock_direction

    # Rank all SKUs by combined live velocity (LightGBM ML for known items, EWMA fallback for new/custom SKUs)
    ranked_live_skus: list[tuple[float, dict[str, Any], float, float, str, str]] = []
    cold_start_count = 0
    for r in sku_records:
        is_cold_start = str(r["sku_id"]).startswith("USR-") or (r["family"] not in FAMILY_CODES)
        if is_cold_start:
            cold_start_count += 1
            ewma = forecast_cold_start_sku(
                r,
                horizon_analysis=horizon_analysis,
                min_payback_days=min_payback_days,
            )
            live_daily_vel = float(ewma["q50_daily"])
            q85_daily = float(ewma["q85_daily"])
            s_ratio = float(ewma["multiplier"])
            method = "ALGORITHMIC_EWMA"
            driver_txt = str(ewma["driver_reason"])
        else:
            fam_info = fam_forecasts.get(r["family"])
            if not fam_info:
                continue
            s_ratio = float(fam_info["surge_ratio"])
            q85_mult = float(fam_info["q85_daily_units"]) / max(1.0, float(fam_info["q50_daily_units"]))
            live_daily_vel = (float(r["base_daily_demand"]) + float(r.get("scanned_out_today", 0)) * 0.45) * s_ratio
            q85_daily = live_daily_vel * q85_mult
            method = "LIGHTGBM_ML"
            driver_txt = str(fam_info["driver_reason"])

        ranked_live_skus.append((live_daily_vel, r, live_daily_vel, q85_daily, method, driver_txt))

        if r["zone"] == "COLD_PERISHABLE" or s_ratio >= 1.25 or s_ratio <= 0.85 or r.get("scanned_out_today", 0) > 0:
            eff_lead = int(r.get("lead_time_days", 3)) + (extra_lead_days if r["temp_zone"] == "AMBIENT" else 0)
            perish_input.append(
                {
                    "sku_id": r["sku_id"],
                    "sku_name": r["sku_name"],
                    "family": r["family"],
                    "temp_zone": r["temp_zone"],
                    "bin_id": r["bin_id"],
                    "stock_qty": int(r["stock_qty"]),
                    "days_to_expiry": int(r["days_to_expiry"]) if r.get("days_to_expiry") is not None else 30,
                    "predicted_daily_demand": live_daily_vel,
                    "q85_daily_demand": q85_daily,
                    "lead_time_days": eff_lead,
                    "on_order_qty": 24,
                    "surge_factor": max(s_ratio, 1.55 if r.get("scanned_out_today", 0) >= 12 else s_ratio),
                }
            )

    ranked_live_skus.sort(key=lambda t: (-int(t[1].get("scanned_out_today", 0)), -t[0]))
    for _, r, vel_q50, vel_q85, method, driver_txt in ranked_live_skus[:12]:
        eff_lead = int(r.get("lead_time_days", 3)) + (extra_lead_days if r["temp_zone"] == "AMBIENT" else 0)
        seven_day_expected = round(vel_q85 * 7.0, 0)
        lead_plus_buffer = round(vel_q85 * (eff_lead + 4), 0)
        to_buy = max(0, int(lead_plus_buffer - int(r["stock_qty"])))
        days_cover = round(int(r["stock_qty"]) / max(vel_q50, 0.5), 1)
        fast_selling_products.append(
            {
                "sku_id": r["sku_id"],
                "sku_name": r["sku_name"],
                "family": r["family"],
                "temp_zone": r["temp_zone"],
                "bin_id": r["bin_id"],
                "live_stock_qty": int(r["stock_qty"]),
                "scanned_out_today": int(r.get("scanned_out_today", 0)),
                "scanned_in_today": int(r.get("scanned_in_today", 0)),
                "ai_daily_velocity": round(vel_q50, 1),
                "ai_7d_expected_need": int(seven_day_expected),
                "days_of_cover": days_cover,
                "expected_stock_to_buy": to_buy,
                "abc_class": r.get("abc_class", "B"),
                "forecast_method": method,
                "driver": driver_txt,
            }
        )

    # 9b. Box-Level Demand-Based Purchasing Plan across ALL 20 categories
    # Pass 1: guarantee top 1 SKU from every represented category (including REDUCE_INTAKE families).
    # Pass 2: add a 2nd SKU from highest-velocity families up to 32 rows.
    demand_purchase_plan: list[dict[str, Any]] = []
    selected_purchase_skus: list[tuple[Any, dict[str, Any], float, float, str, str]] = []
    seen_purchase_fams: dict[str, int] = {}
    for entry in ranked_live_skus:
        fam = entry[1]["family"]
        if seen_purchase_fams.get(fam, 0) == 0:
            selected_purchase_skus.append(entry)
            seen_purchase_fams[fam] = 1
    for entry in ranked_live_skus:
        if len(selected_purchase_skus) >= 32:
            break
        fam = entry[1]["family"]
        if seen_purchase_fams.get(fam, 0) == 1 and entry not in selected_purchase_skus:
            selected_purchase_skus.append(entry)
            seen_purchase_fams[fam] = 2

    for _, r, vel_q50, vel_q85, method, driver_txt in selected_purchase_skus:
        fam = r["family"]
        fam_info = fam_forecasts.get(fam, {})
        s_ratio = float(fam_info.get("surge_ratio", 1.0))
        eff_lead = int(r.get("lead_time_days", 3)) + (extra_lead_days if r["temp_zone"] == "AMBIENT" else 0)
        units_per_box = max(1, int(r.get("pallet_case_pack", 12)))
        curr_units = int(r["stock_qty"])
        curr_boxes = round(curr_units / units_per_box, 1)

        is_cut = s_ratio <= 0.78
        pred_14d_units = int(round((vel_q50 if is_cut else vel_q85) * 14.0))
        pred_14d_boxes = round(pred_14d_units / units_per_box, 1)

        if is_cut:
            rec_boxes = 0
            rec_units = 0
            action = "REDUCE_INTAKE"
        else:
            target_units = vel_q85 * (eff_lead + 10.0)
            shortfall = max(0.0, target_units - curr_units)
            rec_boxes = int(math.ceil(shortfall / units_per_box)) if shortfall >= units_per_box * 0.5 else 0
            rec_units = rec_boxes * units_per_box
            action = "BUY_NOW" if rec_boxes > 0 else "HOLD_OK"

        est_cost_usd = round(rec_units * float(r.get("unit_value_usd", 2.5)), 2)
        demand_purchase_plan.append(
            {
                "sku_id": r["sku_id"],
                "sku_name": r["sku_name"],
                "family": fam,
                "category_label": FAMILY_FRIENDLY.get(fam, fam),
                "temp_zone": r["temp_zone"],
                "units_per_box": units_per_box,
                "current_stock_units": curr_units,
                "current_stock_boxes": curr_boxes,
                "daily_sales_rate": round(vel_q50, 1),
                "predicted_14d_units": pred_14d_units,
                "predicted_14d_boxes": pred_14d_boxes,
                "recommended_boxes_to_buy": rec_boxes,
                "recommended_units_to_buy": rec_units,
                "action": action,
                "surge_delta_pct": round((s_ratio - 1.0) * 100),
                "estimated_cost_usd": est_cost_usd,
                "forecast_method": method,
                "driver_reason": driver_txt,
            }
        )

    demand_purchase_plan.sort(
        key=lambda x: (
            0 if x["action"] == "BUY_NOW" else (1 if x["action"] == "REDUCE_INTAKE" else 2),
            -x["recommended_boxes_to_buy"],
            x["surge_delta_pct"],
        )
    )

    perish_res = evaluate_perishables_and_reorders(
        perish_input,
        shock_direction="UPWARD" if any(f["surge_ratio"] >= 1.25 for f in fam_forecasts.values()) else overall_dir,
    )

    for po in perish_res["supplier_po_alerts"]:
        fam_info = fam_forecasts.get(po["family"], {})
        po["weather_driver"] = fam_info.get("driver_reason", "Forward demand surge")
        if extra_lead_days > 0:
            po["weather_driver"] += f" (+{extra_lead_days}d port delay buffer)"
        unit_val = float(sku_map.get(po["sku_id"], {}).get("unit_value_usd", 3.2))
        po["estimated_order_cost_usd"] = round(po["recommended_po_units"] * unit_val, 0)

    # 10. Efficient Dual-Graph A* Trip & Cooler-Door Batch Plan on User's Painted Grid
    rng = np.random.default_rng(101)
    fast_pool = [r for r in sku_records if r["zone"] == "STATIC_FAST_A"][:80] or sku_records[:20]
    bc_pool = [r for r in sku_records if r["zone"] == "STATIC_BC_CORE"][:140] or sku_records[:20]
    cold_pool = [r for r in sku_records if r["zone"] == "COLD_PERISHABLE"][:60] or sku_records[:10]
    hot_pool = [sku_map[mv["sku_id"]] for mv in (tier1_inbound + tier2_pulls)] or bc_pool[:16]

    picker_waves: list[dict[str, Any]] = []
    chilled_order_lines: list[dict[str, Any]] = []

    for _w in range(8):
        stops: list[tuple[float, float, int, str]] = []
        for _ in range(3):
            r = fast_pool[int(rng.integers(0, len(fast_pool)))]
            stops.append((float(r["x"]), float(r["y"]), 0, r["bin_id"]))
        for _ in range(3):
            r = hot_pool[int(rng.integers(0, len(hot_pool)))]
            if r["sku_id"] in surge_sku_map:
                sx, sy = surge_sku_map[r["sku_id"]]
                stops.append((sx, sy, 0, "SURGE"))
            else:
                stops.append((float(r["x"]), float(r["y"]), int(r["aisle_id"]), r["bin_id"]))
        for _ in range(3):
            r = bc_pool[int(rng.integers(0, len(bc_pool)))]
            stops.append((float(r["x"]), float(r["y"]), int(r["aisle_id"]), r["bin_id"]))
        picker_waves.append({"stops": stops})

        for _ in range(3):
            cr = cold_pool[int(rng.integers(0, len(cold_pool)))]
            chilled_order_lines.append(
                {"sku_id": cr["sku_id"], "sku_name": cr["sku_name"], "bin_id": cr["bin_id"]}
            )

    trip_plan = build_efficient_trip_plan(
        grid=grid,
        tier1_inbound=tier1_inbound,
        tier2_pulls=tier2_pulls,
        cold_front_staging=perish_res["cold_front_staging"],
        picker_waves=picker_waves,
        chilled_order_lines=chilled_order_lines,
        shelf_meta=shelf_meta,
    )

    ai_surroundings = analyze_surroundings_hybrid(
        weather_summary=wx["summary_7d"],
        horizon_analysis=horizon_analysis,
        news_signals=active_news,
        family_forecasts=fam_forecasts,
        top_skus=[t[1] for t in ranked_live_skus[:6]],
    )

    # Generate actionable usage, surroundings, and floor-health recommendations
    candidate_recs: list[dict[str, Any]] = []
    for item in ranked_live_skus[:8]:
        r = item[1]
        if r.get("scanned_out_today", 0) >= 6 and r.get("zone") == "STATIC_BC_CORE":
            candidate_recs.append(
                {
                    "rec_key": f"usage-shift-{r['sku_id']}",
                    "rec_type": "LAYOUT_SHIFT",
                    "title": f"Move Fast-Seller Closer to Dispatch: {r['sku_name'][:34]}",
                    "summary": f"{r['scanned_out_today']} units scanned out today while stored in back bay {r['bin_id']}. Shift to a front Surge Shelf to cut travel.",
                    "sku_id": r["sku_id"],
                    "family": r["family"],
                    "action_payload": {"target_zone": "STATIC_FAST_A", "from_bin": r["bin_id"]},
                }
            )
            break

    for adj in ai_surroundings.get("intake_adjustments", []):
        if adj["action"] == "REDUCE_INTAKE":
            candidate_recs.append(
                {
                    "rec_key": f"reduce-{adj['family']}-{wx['weather_profile']}",
                    "rec_type": "REDUCE_INTAKE",
                    "title": f"Reduce Intake: {adj['label']} ({adj['delta_pct']}%)",
                    "summary": adj["reason"],
                    "sku_id": None,
                    "family": adj["family"],
                    "action_payload": {"multiplier": adj["multiplier"]},
                }
            )
        elif adj["action"] == "INCREASE_ORDER":
            candidate_recs.append(
                {
                    "rec_key": f"boost-{adj['family']}-{wx['weather_profile']}",
                    "rec_type": "INCREASE_ORDER",
                    "title": f"Increase Order: {adj['label']} (+{abs(adj['delta_pct'])}%)",
                    "summary": adj["reason"],
                    "sku_id": None,
                    "family": adj["family"],
                    "action_payload": {"multiplier": adj["multiplier"]},
                }
            )

    if shelf_model["summary"]["blocked_count"] > 0:
        b_cnt = shelf_model["summary"]["blocked_count"]
        candidate_recs.append(
            {
                "rec_key": f"blocked-shelves-{b_cnt}",
                "rec_type": "SHELF_BLOCKED",
                "title": f"{b_cnt} Blocked Shelf Cell(s) Need Aisle Access",
                "summary": "Painted shelves surrounded by walls or other shelves cannot be reached. Open an adjacent aisle in Edit Layout.",
                "sku_id": None,
                "family": None,
                "action_payload": {"blocked_cells": shelf_model["summary"]["blocked_cells"][:6]},
            }
        )

    recommendations = sync_recommendations(candidate_recs)

    scans_info = get_recent_scans(limit=15)
    shift_id = f"SHIFT-{eff_location.upper()[:4]}-{datetime.now(timezone.utc).strftime('%m%d-%H%M')}"
    total_rearrangements = len(tier1_inbound) + len(tier2_pulls)
    est_daily_pick_savings_usd = round(
        sum(m["net_gain_selected_usd"] for m in (tier1_inbound + tier2_pulls)),
        2,
    )

    total_shelves_cnt = max(1, int(shelf_model["summary"]["total_shelves"]))
    static_racks_preserved_pct = max(
        50,
        min(100, round(100.0 * (total_shelves_cnt - len(tier2_pulls)) / total_shelves_cnt)),
    )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "shift_id": shift_id,
        "location": {
            "location_id": wx["location_id"],
            "location_name": wx["location_name"],
            "region": wx["region"],
            "coordinates": wx["coordinates"],
        },
        "layout_grid": {
            "name": layout_data["name"],
            "rows": layout_data["rows"],
            "cols": layout_data["cols"],
            "cell_size_m": layout_data["cell_size_m"],
            "setup_complete": layout_data["setup_complete"],
            "grid": grid,
            "shelf_meta": shelf_meta,
            "profile": layout_data.get("profile", {}),
            "shelf_model": shelf_model,
            "surge_shelf_rcs": [list(rc) for rc in surge_shelves],
        },
        "ai_surroundings": ai_surroundings,
        "forecast_mode_notice": {
            "cold_start_sku_count": cold_start_count,
            "primary_model": "LightGBM Quantile ML (Q20/Q50/Q85)",
            "fallback_algorithm": "Single-Period Exponential Blend (alpha=0.35 Cold-Start Heuristic)",
            "warning": (
                f"Using Algorithmic Exponential Smoothing for {cold_start_count} new/custom item(s) without historical sales data. "
                "LightGBM ML handles established items and takes over once scan history accumulates."
                if cold_start_count > 0
                else None
            ),
        },
        "recommendations": recommendations,
        "weather": {
            "source": wx["source"],
            "weather_profile": wx["weather_profile"],
            "live_api": wx["live_api"],
            "is_adjusted": wx["is_adjusted"],
            "summary_7d": wx["summary_7d"],
            "horizon_analysis": horizon_analysis,
            "daily_forecast": wx["daily_forecast"],
        },
        "news_feed": {
            "feed_source": news_feed["feed_source"],
            "live_rss": news_feed["live_rss"],
            "active_signal_ids": sorted({s["signal_id"] for s in active_news}),
            "signals": all_signals,
        },
        "operational_signal": parsed_note,
        "parameters": {
            "c_labor_usd": c_labor_usd,
            "c_move_usd": c_move_usd,
            "tau_usd": tau_usd,
            "max_rearrangements": max_rearrangements,
            "min_payback_days": min_payback_days,
            "festival_promo_active": festival_promo_active,
            "b2b_promo_families": b2b_promo_families or [],
            "extra_lead_time_days": extra_lead_days,
            "usd_to_lkr": USD_TO_LKR,
        },
        "summary_kpis": {
            "total_skus_monitored": len(sku_records),
            "direct_lorry_drops": len(tier1_inbound),
            "gated_rack_pulls": len(tier2_pulls),
            "total_layout_updates": total_rearrangements,
            "suppressed_transient_count": len(suppressed_transient_skus),
            "static_racks_preserved_pct": static_racks_preserved_pct,
            "estimated_3day_net_savings_usd": est_daily_pick_savings_usd,
            "restock_alerts_count": len(perish_res["supplier_po_alerts"]),
            "fefo_expiry_alerts_count": len(perish_res["fefo_rescue_alerts"]),
            "cold_airlock_staged_count": len(perish_res["cold_front_staging"]),
            "deadhead_saved_pct": trip_plan["summary"]["deadhead_saved_pct"],
            "deadhead_meters_saved": trip_plan["summary"]["deadhead_meters_saved"],
            "aisle_wait_minutes": trip_plan["summary"]["aisle_wait_minutes"],
            "aisle_conflicts": trip_plan["summary"]["aisle_conflicts"],
            "batched_door_openings": trip_plan["summary"]["batched_door_openings"],
            "door_openings_saved": trip_plan["summary"]["door_openings_saved"],
            "door_reduction_pct": trip_plan["summary"]["door_reduction_pct"],
            "thermal_open_minutes_saved": trip_plan["summary"]["thermal_open_minutes_saved"],
            "total_scans_logged": scans_info["scan_count"],
        },
        "ai_family_forecasts": sorted(fam_forecasts.values(), key=lambda x: -x["surge_ratio"]),
        "fast_selling_products": fast_selling_products,
        "demand_purchase_plan": demand_purchase_plan,
        "recent_scans": scans_info["recent_scans"],
        "last_scan_id": scans_info["last_scan_id"],
        "layout_plan": {
            "tier1_inbound": tier1_inbound,
            "tier2_pulls": tier2_pulls,
            "suppressed_transient_skus": suppressed_transient_skus,
            "occupied_surge_bays": [
                {
                    "bay_id": mv["target_surge_bay"],
                    "x": mv["target_x"],
                    "y": mv["target_y"],
                    "sku_id": mv["sku_id"],
                    "sku_name": mv["sku_name"],
                    "family": mv["family"],
                    "ergonomic_tier": mv["ergonomic_tier"],
                    "co_pick_group": mv["co_pick_group"],
                    "tier": 1 if mv["decision"] == "APPROVED_TIER1_INBOUND" else 2,
                }
                for mv in (tier1_inbound + tier2_pulls)
            ],
            "metabolic_ledger": milp_res["ledger"][:36],
            "solver_time_ms": milp_res["solver_time_ms"],
        },
        "stocking_and_fefo": perish_res,
        "trip_plan": trip_plan,
        "hygiene_summary": hygiene_summary,
    }

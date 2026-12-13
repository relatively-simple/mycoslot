"""Tests for forward-horizon persistence gating, news RSS signals, human factors & trip efficiency."""

from backend.sensing.live_ai_planner import generate_live_warehouse_plan
from backend.sensing.news_rss_agent import fetch_live_sri_lanka_news


def test_transient_1day_rain_does_not_shift_umbrellas_but_approaching_season_does():
    # Rained heavily today (54mm) but dry Days +2..+13 -> must NOT relocate rain gear
    today_only = generate_live_warehouse_plan(
        location_id="colombo_kelaniya",
        weather_profile="rain_today_only",
        active_signal_ids=[],
        festival_promo_active=False,
    )
    rain_today_fam = next(f for f in today_only["ai_family_forecasts"] if f["family"] == "RAIN_GEAR")
    assert rain_today_fam["relocation_eligible"] is False
    assert today_only["summary_kpis"]["total_layout_updates"] == 0
    assert len(today_only["layout_plan"]["suppressed_transient_skus"]) >= 1

    # Dry today (1.5mm) but sustained rainy season Days +2..+13 -> proactively stage rain gear
    approaching = generate_live_warehouse_plan(
        location_id="colombo_kelaniya",
        weather_profile="approaching_monsoon",
        active_signal_ids=[],
        festival_promo_active=False,
    )
    rain_app_fam = next(f for f in approaching["ai_family_forecasts"] if f["family"] == "RAIN_GEAR")
    assert rain_app_fam["relocation_eligible"] is True
    assert approaching["summary_kpis"]["total_layout_updates"] >= 10
    assert approaching["summary_kpis"]["restock_alerts_count"] >= 1


def test_live_news_rss_and_human_slotting_factors():
    news = fetch_live_sri_lanka_news()
    assert len(news["signals"]) >= 3

    plan = generate_live_warehouse_plan(
        location_id="biyagama",
        weather_profile="approaching_monsoon",
        festival_promo_active=True,
        max_rearrangements=8,
    )
    moves = plan["layout_plan"]["tier1_inbound"] + plan["layout_plan"]["tier2_pulls"]
    assert len(moves) >= 5
    for mv in moves:
        assert mv["ergonomic_tier"] in {"HEAVY_BASE", "STANDARD_MID", "FRAGILE_TOP"}
        assert mv["co_pick_group"]


def test_dual_command_trips_cut_deadhead_and_avoid_congestion():
    plan = generate_live_warehouse_plan(
        location_id="biyagama",
        weather_profile="approaching_monsoon",
        max_rearrangements=8,
    )
    tp = plan["trip_plan"]
    assert tp["summary"]["deadhead_saved_pct"] > 0.0
    assert tp["summary"]["deadhead_meters_saved"] > 0.0
    assert tp["summary"]["aisle_conflicts"] == 0
    assert tp["summary"]["aisle_wait_minutes"] == 0.0


def test_cooler_door_batching_and_cold_chain_isolation():
    plan = generate_live_warehouse_plan(
        location_id="jaffna",
        weather_profile="sustained_heatwave",
        festival_promo_active=True,
    )
    tp = plan["trip_plan"]
    assert tp["summary"]["batched_door_openings"] <= 4
    assert tp["summary"]["batched_door_openings"] < tp["summary"]["unbatched_door_openings"]
    assert tp["summary"]["door_openings_saved"] > 0

    for mv in plan["layout_plan"]["tier1_inbound"] + plan["layout_plan"]["tier2_pulls"]:
        assert mv["temp_zone"] != "CHILLED"


def test_sunny_weather_cuts_umbrella_intake_and_notifies():
    sunny = generate_live_warehouse_plan(
        location_id="colombo_kelaniya",
        weather_profile="sustained_heatwave",
        active_signal_ids=[],
        festival_promo_active=False,
    )
    rain_fc = next(f for f in sunny["ai_family_forecasts"] if f["family"] == "RAIN_GEAR")
    assert rain_fc["surge_ratio"] < 0.70
    assert "decrease umbrella" in rain_fc["driver_reason"].lower()

    adjs = sunny["ai_surroundings"]["intake_adjustments"]
    rain_adj = next(a for a in adjs if a["family"] == "RAIN_GEAR")
    assert rain_adj["action"] == "REDUCE_INTAKE"

    rec_types = {r["rec_type"] for r in sunny["recommendations"]}
    assert "REDUCE_INTAKE" in rec_types


def test_cold_start_custom_sku_uses_algorithmic_ewma_with_warning():
    from backend.db.database import reset_inventory_from_parquet, upsert_inventory_table_items

    upsert_inventory_table_items(
        [
            {
                "sku_name": "Custom Monsoon Umbrella Pro",
                "family": "RAIN_GEAR",
                "stock_qty": 30,
                "base_daily_demand": 220.0,
                "temp_zone": "AMBIENT",
            }
        ]
    )
    plan = generate_live_warehouse_plan(location_id="colombo_kelaniya", weather_profile="approaching_monsoon")
    notice = plan["forecast_mode_notice"]
    assert notice["cold_start_sku_count"] >= 1
    assert notice["warning"] is not None
    assert "Exponential Smoothing" in notice["warning"]

    ewma_items = [p for p in plan["fast_selling_products"] if p.get("forecast_method") == "ALGORITHMIC_EWMA"]
    assert len(ewma_items) >= 1

    reset_inventory_from_parquet()


def test_news_factor_constants_trigger_surroundings_adjustments():
    from backend.sensing.llm_surroundings_agent import analyze_surroundings_hybrid
    from backend.sensing.news_rss_agent import FACTOR_HEALTH_DENGUE_ALERT, FACTOR_SUPPLY_PORT_DELAY

    out = analyze_surroundings_hybrid(
        weather_summary={"total_rain_mm": 12.0, "avg_max_temp_c": 29.0},
        horizon_analysis={"forward_wet_days_count": 2, "forward_hot_days_count": 0, "avg_forward_temp_c": 29.0, "forward_rain_total_mm": 15.0, "regime_label": "NEUTRAL"},
        news_signals=[
            {"factor_type": FACTOR_SUPPLY_PORT_DELAY, "headline": "Colombo Port container delay"},
            {"factor_type": FACTOR_HEALTH_DENGUE_ALERT, "headline": "MOH dengue risk bulletin"},
        ],
        family_forecasts={},
        top_skus=[],
    )
    fams = {a["family"]: a["action"] for a in out["intake_adjustments"]}
    assert fams.get("DRY_RATIONS") == "INCREASE_ORDER"
    assert fams.get("MOSQUITO_CARE") == "INCREASE_ORDER"


def test_paired_aisle_sweep_visits_both_drop_stops_and_unique_surge_bays():
    plan = generate_live_warehouse_plan(
        location_id="colombo_kelaniya",
        weather_profile="approaching_monsoon",
        max_rearrangements=10,
    )
    all_moves = plan["layout_plan"]["tier1_inbound"] + plan["layout_plan"]["tier2_pulls"]
    assigned_bays = [m["target_surge_bay"] for m in all_moves]
    assert len(assigned_bays) == len(set(assigned_bays)), "Surge bay slot collision detected!"
    for mv in all_moves:
        assert len(mv.get("waypoints", [])) >= 2, f"Move {mv['sku_id']} missing A* waypoints"

    for loop in plan["trip_plan"]["forklift_loops"]:
        if loop["trip_type"] == "PAIRED_AISLE_SWEEP":
            drop_labels = [w["label"] for w in loop["waypoints"] if w["label"].startswith("Drop ")]
            assert len(drop_labels) == 2, f"PAIRED_AISLE_SWEEP missing second drop stop: {drop_labels}"

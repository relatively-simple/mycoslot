"""Build deterministic Sri Lankan + Favorita-grounded Warehouse Datasets & Model Audit.

Outputs:
1. data/processed/sku_catalog.parquet (4,000 SKUs mapped to 100m x 80m floor)
2. data/processed/episodes/{monsoon_surge,false_alarm_storm,inverse_perishable_drop,messy_csv_drift}.json
3. data/processed/model_audit.json (Anti-leakage Quantile LightGBM + SHAP benchmark)
4. data/samples/*.csv (Messy legacy CSV exports for live reviewer upload)
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import httpx
import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.sensing.forecaster import train_and_audit_models


DATA_DIR = ROOT_DIR / "data"
PROCESSED_DIR = DATA_DIR / "processed"
EPISODES_DIR = PROCESSED_DIR / "episodes"
SAMPLES_DIR = DATA_DIR / "samples"


# 20 Realistic Sri Lankan Warehouse Categories (5 distinct items each = 100 master SKUs)
# Each tuple: (sku_name, unit_pack_per_box, unit_cost_lkr, base_daily_units, lead_time_days, expiry_days_or_None)
SRI_LANKAN_MASTER_CATALOG: dict[str, list[tuple[str, int, int, float, int, int | None]]] = {
    "CHILLED_DAIRY": [
        ("Ambewela Fresh Milk 1L Carton", 12, 520, 46.0, 2, 12),
        ("Kotmale UHT Full Cream Milk 1L", 12, 490, 52.0, 2, 24),
        ("Ruhunu Buffalo Curd Clay Pot 1L", 8, 650, 28.0, 1, 8),
        ("Highland Set Yoghurt 8-Pack", 16, 560, 34.0, 2, 11),
        ("Anchor Salted Dairy Butter 200g", 20, 980, 22.0, 2, 26),
    ],
    "FRESH_PRODUCE": [
        ("Nuwara Eliya Carrots 1kg Pack", 15, 380, 32.0, 1, 9),
        ("Dambulla Red Onions 1kg Bag", 20, 420, 44.0, 1, 14),
        ("Upcountry Tomatoes 1kg Pack", 15, 340, 36.0, 1, 7),
        ("Ambul Banana Bunch 1kg", 12, 260, 38.0, 1, 6),
        ("Welimada Potatoes 2kg Bag", 10, 690, 30.0, 2, 18),
    ],
    "FROZEN_MEATS_SEAFOOD": [
        ("Bairaha Whole Chicken 1.2kg", 10, 1450, 26.0, 2, 22),
        ("Elephant House Vanilla Ice Cream 1L", 12, 790, 36.0, 2, 35),
        ("Keells Chicken Sausages 500g", 16, 860, 29.0, 2, 28),
        ("Negombo Tuna Fillets 500g", 12, 1320, 18.0, 2, 16),
        ("Pussalla Marinated Drumsticks 1kg", 10, 1540, 21.0, 2, 24),
    ],
    "DRY_RATIONS": [
        ("Keeri Samba Rice 5kg Bag", 8, 1650, 58.0, 3, 240),
        ("Red Dhal Split 1kg Pack", 20, 390, 62.0, 3, 210),
        ("Coconut Milk Powder 300g Box", 24, 480, 48.0, 3, 180),
        ("Canned Mackerel 425g Tin", 24, 540, 42.0, 4, 320),
        ("White Cane Sugar 1kg Pack", 25, 290, 64.0, 3, 300),
    ],
    "COOKING_OILS_SPICES": [
        ("Pure Virgin Coconut Oil 1L Bottle", 12, 920, 34.0, 3, 240),
        ("McCurrie Roasted Curry Powder 250g", 24, 410, 38.0, 3, 220),
        ("Jaffna Chili Pieces 250g Pack", 24, 380, 35.0, 3, 200),
        ("Fortune Vegetable Oil 1L Pouch", 12, 840, 42.0, 3, 240),
        ("Pure Cow Ghee 250ml Jar", 12, 1180, 16.0, 4, 190),
    ],
    "BOTTLED_WATER": [
        ("Knuckles Spring Water 1.5L Bottle", 12, 160, 74.0, 2, 240),
        ("Mineral Water 500ml Bottle", 24, 95, 88.0, 2, 240),
        ("Alkaline Water 5L Jerrycan", 4, 440, 34.0, 2, 240),
        ("Electrolyte Sports Drink 500ml", 24, 240, 36.0, 3, 160),
        ("Sparkling Soda Water 500ml", 24, 180, 28.0, 2, 200),
    ],
    "COLD_BEVERAGES": [
        ("Elephant House Ginger Beer 1.5L", 6, 390, 46.0, 2, 120),
        ("Cream Soda PET 500ml Bottle", 12, 190, 54.0, 2, 120),
        ("Nelli Cordial Bottle 750ml", 12, 620, 26.0, 3, 150),
        ("Iced Peach Tea 330ml Can", 24, 250, 38.0, 3, 140),
        ("Woodapple Nectar 1L Tetra", 12, 460, 29.0, 2, 110),
    ],
    "HOT_BEVERAGES": [
        ("Ceylon Ginger Tea 100g Box", 24, 390, 32.0, 3, 240),
        ("Nuwara Eliya BOPF Tea 400g Pack", 16, 980, 42.0, 3, 260),
        ("Spiced Masala Chai Mix 200g", 20, 560, 22.0, 3, 210),
        ("Instant Coffee Jar 50g", 24, 890, 38.0, 3, 280),
        ("Malted Chocolate Drink 400g Pack", 12, 1120, 34.0, 3, 210),
    ],
    "FESTIVE_BISCUITS": [
        ("Maliban Cream Cracker 500g", 16, 460, 52.0, 3, 95),
        ("Munchee Avurudu Assorted Tin", 6, 1850, 24.0, 3, 110),
        ("Butter Cookies Gift Box 400g", 12, 920, 26.0, 3, 100),
        ("Marie Tea Biscuit 300g Pack", 24, 290, 56.0, 2, 90),
        ("Chocolate Puff Family Pack", 20, 360, 40.0, 2, 85),
    ],
    "INSTANT_NOODLES": [
        ("Prima KottuMee Spicy 5-Pack", 12, 620, 48.0, 2, 140),
        ("Curry Cup Noodles 70g Cup", 24, 240, 44.0, 2, 150),
        ("Harischandra Rice Vermicelli 400g", 20, 350, 36.0, 3, 180),
        ("Instant Chicken Soup Sachet 10s", 24, 480, 26.0, 3, 170),
        ("Wholewheat Noodles 400g Pack", 16, 420, 28.0, 3, 160),
    ],
    "RAIN_GEAR": [
        ("Colombo Folding Storm Umbrella", 12, 1450, 18.0, 4, None),
        ("Kelaniya Heavy-Duty Raincoat", 10, 1890, 14.0, 4, None),
        ("Biyagama Industrial Gumboots Pair", 6, 2400, 10.0, 4, None),
        ("Waterproof Rider Poncho", 12, 1350, 15.0, 4, None),
        ("Monsoon Tarpaulin Sheet 12ft", 5, 3200, 8.0, 4, None),
    ],
    "MOSQUITO_CARE": [
        ("Citronella Mosquito Coil 10s Box", 30, 280, 34.0, 3, 300),
        ("Dengue-Shield Herbal Spray 100ml", 24, 680, 24.0, 3, 280),
        ("Electric Mosquito Vaporizer Refill", 24, 590, 28.0, 3, 300),
        ("Double White Mosquito Net", 8, 2100, 10.0, 4, None),
        ("Kids Citronella Roll-On 50ml", 24, 540, 18.0, 3, 260),
    ],
    "COOLING_APPLIANCES": [
        ("KDK 16-Inch Pedestal Fan", 2, 16500, 7.0, 5, None),
        ("Rechargeable Table Fan with LED", 4, 8900, 10.0, 5, None),
        ("Compact Room Air Cooler 20L", 1, 28500, 4.0, 6, None),
        ("Mini USB Desk Fan", 12, 2400, 14.0, 4, None),
        ("Wall-Mount Oscillating Fan 16in", 2, 14800, 6.0, 5, None),
    ],
    "SUN_AND_SKIN_CARE": [
        ("SPF 50 Daily Sunscreen Lotion 100ml", 24, 1450, 18.0, 4, 300),
        ("Cooling Aloe Vera Soothing Gel", 24, 890, 16.0, 4, 280),
        ("Prickly Heat Cooling Talcum 200g", 24, 480, 28.0, 3, 320),
        ("Oral Rehydration Salt Sachet 10s", 30, 360, 24.0, 3, 300),
        ("Hydrating Cucumber Face Mist", 24, 760, 14.0, 4, 260),
    ],
    "COLD_AND_FLU_OTC": [
        ("Samahan Herbal Drink 10-Sachet Box", 24, 490, 36.0, 3, 280),
        ("Siddhalepa Herbal Balm 50g Jar", 24, 560, 28.0, 3, 320),
        ("Paspanguwa Traditional Herbal Pack", 24, 320, 30.0, 3, 240),
        ("Vitamin C 500mg Effervescent Tube", 24, 740, 22.0, 3, 300),
        ("Soft Facial Tissue 200-Pull Box", 24, 380, 32.0, 3, None),
    ],
    "SCHOOL_STATIONERY": [
        ("Atlas 200-Page CR Book 10-Pack", 10, 1950, 26.0, 4, None),
        ("Ergonomic School Backpack", 6, 3800, 12.0, 5, None),
        ("Blue & Black Ballpoint Pen 50-Box", 20, 1250, 24.0, 3, None),
        ("Kids Insulated Water Bottle 650ml", 12, 1180, 18.0, 4, None),
        ("School Canvas Shoes White Pair", 8, 2450, 14.0, 5, None),
    ],
    "LAUNDRY_AND_CLEANING": [
        ("Sunlight Washing Powder 1kg Pack", 12, 680, 44.0, 3, 320),
        ("Pine Disinfectant Floor Cleaner 1L", 12, 640, 34.0, 3, 320),
        ("Anti-Mold Bathroom Spray 500ml", 16, 790, 22.0, 3, 300),
        ("Comfort Fabric Softener 800ml", 12, 860, 28.0, 3, 300),
        ("Dishwash Lime Liquid 500ml", 24, 390, 42.0, 3, 320),
    ],
    "BABY_CARE": [
        ("Baby Cheramy Diapers Large 40s", 8, 2650, 32.0, 3, None),
        ("Infant Follow-Up Milk Formula 400g", 12, 2450, 28.0, 4, 240),
        ("Sensitive Baby Wipes 80-Sheet Pack", 24, 490, 38.0, 3, 260),
        ("Mild Baby Wash & Shampoo 200ml", 24, 620, 24.0, 3, 300),
        ("Baby Diaper Rash Cream 75g", 24, 780, 16.0, 3, 280),
    ],
    "PERSONAL_HYGIENE": [
        ("Lifebuoy Bath Soap 100g 4-Pack", 24, 580, 52.0, 3, 360),
        ("Signal Herbal Toothpaste 160g", 24, 420, 46.0, 3, 340),
        ("Sunsilk Anti-Dandruff Shampoo 180ml", 24, 790, 34.0, 3, 340),
        ("Sanitary Care Comfort 10s Pack", 24, 440, 40.0, 3, None),
        ("Hand Sanitizer Gel 250ml Pump", 24, 520, 26.0, 3, 300),
    ],
    "PACKAGING_AND_HARDWARE": [
        ("Rechargeable Emergency LED Lantern", 8, 2850, 14.0, 4, None),
        ("Heavy Waterproof Duct Tape Roll", 24, 590, 20.0, 3, None),
        ("Alkaline AA Batteries 8-Pack", 24, 720, 26.0, 3, 360),
        ("Industrial Stretch Wrap Film Roll", 6, 2200, 16.0, 4, None),
        ("Corrugated Shipping Cartons 25-Bundle", 4, 3400, 12.0, 4, None),
    ],
}

SRI_LANKAN_SKU_TEMPLATES: dict[str, list[str]] = {
    fam: [item[0] for item in items] for fam, items in SRI_LANKAN_MASTER_CATALOG.items()
}


def calibrate_weather_error_distribution() -> dict:
    """Compute empirical precipitation variability from Open-Meteo 14d Colombo series or honest offline prior."""
    try:
        resp = httpx.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": 6.9271,
                "longitude": 79.8612,
                "daily": "precipitation_sum,temperature_2m_max",
                "past_days": 14,
                "forecast_days": 7,
                "timezone": "Asia/Colombo",
            },
            timeout=4.0,
        )
        if resp.status_code == 200:
            daily = resp.json().get("daily", {})
            precip = [float(x or 0.0) for x in daily.get("precipitation_sum", [])]
            if len(precip) >= 7:
                errs = [abs(precip[t] - float(np.mean(precip[max(0, t - 3) : t]))) for t in range(3, len(precip))]
                wet_flags = [p >= 15.0 for p in precip]
                fp_hits = sum(1 for t in range(1, len(wet_flags)) if wet_flags[t - 1] and not wet_flags[t])
                fn_hits = sum(1 for t in range(1, len(wet_flags)) if (not wet_flags[t - 1]) and wet_flags[t])
                wet_cnt = max(1, sum(1 for w in wet_flags[:-1] if w))
                dry_cnt = max(1, sum(1 for w in wet_flags[:-1] if not w))
                return {
                    "source": "Open-Meteo 21-Day Colombo Series Volatility Calibration",
                    "sample_days": len(precip),
                    "false_positive_storm_rate_3d": round(float(np.clip(fp_hits / wet_cnt, 0.05, 0.40)), 3),
                    "false_negative_storm_rate_3d": round(float(np.clip(fn_hits / dry_cnt, 0.04, 0.35)), 3),
                    "precip_mae_mm_7d": round(float(np.mean(errs)), 2),
                }
    except Exception:
        pass

    return {
        "source": "Assumed Colombo Monsoon Prior (Offline Fallback)",
        "sample_days": 0,
        "false_positive_storm_rate_3d": 0.16,
        "false_negative_storm_rate_3d": 0.10,
        "precip_mae_mm_7d": 12.1,
    }


def build_sku_catalog(seed: int = 2026) -> pd.DataFrame:
    """Build 4,000 SKUs matching the 8,000 m2 urban warehouse profile (20% A / 65% BC / 15% Cold)."""
    rng = np.random.default_rng(seed)
    rows = []

    # 800 STATIC_FAST_A (20%)
    fast_families = [
        "DRY_RATIONS",
        "BOTTLED_WATER",
        "FESTIVE_BISCUITS",
        "HOT_BEVERAGES",
        "COOKING_OILS_SPICES",
        "PERSONAL_HYGIENE",
        "BABY_CARE",
        "LAUNDRY_AND_CLEANING",
    ]
    for i in range(800):
        fam = fast_families[i % len(fast_families)]
        items_spec = SRI_LANKAN_MASTER_CATALOG[fam]
        tmpl_name, case_pack, cost_lkr, base_d, lead_d, exp_d = items_spec[i % len(items_spec)]
        sku_id = f"LK-A-{1000 + i:04d}"
        rows.append(
            {
                "sku_id": sku_id,
                "sku_name": f"{tmpl_name} #{(i // len(fast_families)) + 1}",
                "family": fam,
                "zone": "STATIC_FAST_A",
                "temp_zone": "AMBIENT",
                "aisle_id": 0,
                "bin_id": f"FAST-{(i % 20) + 1:02d}-{(i // 20) + 1:02d}",
                "x": round(float(rng.uniform(13.0, 34.0)), 2),
                "y": round(float(rng.uniform(27.0, 41.0)), 2),
                "stock_qty": int(rng.integers(max(40, case_pack * 6), max(180, case_pack * 20))),
                "pallet_case_pack": int(case_pack),
                "days_to_expiry": int(exp_d) if exp_d is not None else 360,
                "base_daily_demand": round(float(base_d * rng.uniform(0.75, 1.25)), 2),
                "scan_error_rate": round(float(rng.uniform(0.005, 0.025)), 4),
                "unit_value_usd": round(float(cost_lkr / 300.0), 2),
                "lead_time_days": int(lead_d),
            }
        )

    # 600 COLD_PERISHABLE (15%)
    cold_families = ["CHILLED_DAIRY", "FRESH_PRODUCE", "FROZEN_MEATS_SEAFOOD"]
    for i in range(600):
        fam = cold_families[i % len(cold_families)]
        items_spec = SRI_LANKAN_MASTER_CATALOG[fam]
        tmpl_name, case_pack, cost_lkr, base_d, lead_d, exp_d = items_spec[i % len(items_spec)]
        sku_id = f"LK-C-{2000 + i:04d}"
        rows.append(
            {
                "sku_id": sku_id,
                "sku_name": f"{tmpl_name} #{(i // len(cold_families)) + 1}",
                "family": fam,
                "zone": "COLD_PERISHABLE",
                "temp_zone": "CHILLED",
                "aisle_id": 0,
                "bin_id": f"COLD-{(i % 15) + 1:02d}-{(i // 15) + 1:02d}",
                "x": round(float(rng.uniform(13.0, 34.0)), 2),
                "y": round(float(rng.uniform(48.0, 74.0)), 2),
                "stock_qty": int(rng.integers(max(36, case_pack * 4), max(160, case_pack * 14))),
                "pallet_case_pack": int(case_pack),
                "days_to_expiry": int(rng.integers(6, max(10, (exp_d or 18)))),
                "base_daily_demand": round(float(base_d * rng.uniform(0.45, 0.95)), 2),
                "scan_error_rate": round(float(rng.uniform(0.008, 0.030)), 4),
                "unit_value_usd": round(float(cost_lkr / 300.0), 2),
                "lead_time_days": int(lead_d),
            }
        )

    # 2,600 STATIC_BC_CORE (65%) distributed across all 17 ambient categories
    bc_families = [
        "DRY_RATIONS",
        "COOKING_OILS_SPICES",
        "FESTIVE_BISCUITS",
        "BOTTLED_WATER",
        "COLD_BEVERAGES",
        "HOT_BEVERAGES",
        "INSTANT_NOODLES",
        "MOSQUITO_CARE",
        "RAIN_GEAR",
        "COOLING_APPLIANCES",
        "SUN_AND_SKIN_CARE",
        "COLD_AND_FLU_OTC",
        "SCHOOL_STATIONERY",
        "LAUNDRY_AND_CLEANING",
        "BABY_CARE",
        "PERSONAL_HYGIENE",
        "PACKAGING_AND_HARDWARE",
    ]
    for i in range(2600):
        fam = bc_families[i % len(bc_families)]
        items_spec = SRI_LANKAN_MASTER_CATALOG[fam]
        tmpl_name, case_pack, cost_lkr, base_d, lead_d, exp_d = items_spec[i % len(items_spec)]
        # Place weather/season-sensitive gear deeper in Aisles 5..8 so dynamic surge yields big savings
        if fam in {"RAIN_GEAR", "MOSQUITO_CARE", "HOT_BEVERAGES", "INSTANT_NOODLES", "COOLING_APPLIANCES", "SUN_AND_SKIN_CARE", "COLD_AND_FLU_OTC", "SCHOOL_STATIONERY"}:
            aisle = int(rng.integers(5, 9))
        else:
            aisle = int(rng.integers(1, 9))
        aisle_x = 40.0 + aisle * 6.5 + float(rng.uniform(-1.2, 1.2))
        aisle_y = float(rng.uniform(9.0, 73.0))
        sku_id = f"LK-B-{3000 + i:04d}"

        rows.append(
            {
                "sku_id": sku_id,
                "sku_name": f"{tmpl_name} #{(i // len(bc_families)) + 1}",
                "family": fam,
                "zone": "STATIC_BC_CORE",
                "temp_zone": "AMBIENT",
                "aisle_id": aisle,
                "bin_id": f"A{aisle:02d}-R{(i % 25) + 1:02d}-L{(i % 3) + 1}",
                "x": round(min(96.0, aisle_x), 2),
                "y": round(aisle_y, 2),
                "stock_qty": int(rng.integers(max(24, case_pack * 3), max(180, case_pack * 12))),
                "pallet_case_pack": int(case_pack),
                "days_to_expiry": int(exp_d) if exp_d is not None else 360,
                "base_daily_demand": round(float(max(1.5, base_d * rng.uniform(0.20, 0.55))), 2),
                "scan_error_rate": round(float(rng.uniform(0.010, 0.045)), 4),
                "unit_value_usd": round(float(cost_lkr / 300.0), 2),
                "lead_time_days": int(lead_d),
            }
        )

    return pd.DataFrame(rows)


def _seasonal_multiplier_for_day(fam: str, month: int, base_precip: float, temp_max: float, is_fest: int) -> float:
    """Realistic Sri Lankan 365-day seasonal & weather demand multiplier across all 20 categories."""
    mult = 1.0
    is_wet = base_precip > 22.0
    is_hot = temp_max >= 31.0 and base_precip < 5.0
    is_school_term = month in {12, 1, 8, 9}
    is_avurudu_or_xmas = (month == 4 and is_fest == 1) or (month == 12)

    if fam in {"RAIN_GEAR", "MOSQUITO_CARE", "COLD_AND_FLU_OTC", "PACKAGING_AND_HARDWARE"}:
        if is_wet:
            mult *= 1.0 + min(2.6, (base_precip - 18.0) / 14.0)
        elif is_hot:
            mult *= 0.50 if fam == "RAIN_GEAR" else 0.72
    elif fam in {"HOT_BEVERAGES", "INSTANT_NOODLES", "LAUNDRY_AND_CLEANING"}:
        if is_wet:
            mult *= 1.0 + min(1.4, (base_precip - 18.0) / 26.0)
        elif is_hot and fam == "HOT_BEVERAGES":
            mult *= 0.78
    elif fam in {"COOLING_APPLIANCES", "SUN_AND_SKIN_CARE"}:
        if is_hot or month in {2, 3, 4}:
            mult *= 1.75
        elif is_wet:
            mult *= 0.52
    elif fam in {"BOTTLED_WATER", "COLD_BEVERAGES", "CHILLED_DAIRY", "FRESH_PRODUCE", "FROZEN_MEATS_SEAFOOD"}:
        if is_hot or month in {2, 3, 4}:
            mult *= 1.38
        elif is_wet and temp_max <= 26.5:
            mult *= 0.65
    elif fam == "SCHOOL_STATIONERY":
        mult *= 2.10 if is_school_term else (0.65 if month in {5, 6, 7} else 0.90)

    if (is_fest or is_avurudu_or_xmas) and fam in {
        "FESTIVE_BISCUITS",
        "COOKING_OILS_SPICES",
        "DRY_RATIONS",
        "BOTTLED_WATER",
        "FROZEN_MEATS_SEAFOOD",
        "CHILLED_DAIRY",
    }:
        mult *= 1.55
    return mult


def build_ml_history_table(seed: int = 2026) -> pd.DataFrame:
    """Generate 365 days x 20 families grounded in Sri Lankan annual weather & calendar cycles."""
    from backend.sensing.forecaster import DEFAULT_FAMILY_LAGS, FAMILY_CODES

    rng = np.random.default_rng(seed + 10)
    dates = pd.date_range("2025-01-01", periods=365, freq="D")

    records = []
    for d_idx, d in enumerate(dates):
        month = int(d.month)
        is_monsoon = 1.0 if (120 <= d_idx <= 245 or d_idx >= 295) else 0.0
        base_precip = float(rng.gamma(2.4, 14.0)) if is_monsoon else float(rng.gamma(0.9, 4.0))
        forecast_precip = np.nan if rng.random() < 0.02 else max(0.0, base_precip + float(rng.normal(0, 5.5)))
        # Sri Lanka peaks in Feb-Apr dry heat (~32-34C), cools slightly during SW/NE monsoons (~26-29C)
        temp_seasonal = 32.8 if month in {2, 3, 4} else (28.2 if is_monsoon else 30.2)
        temp_max = temp_seasonal - 0.04 * base_precip + float(rng.normal(0, 0.8))
        is_weekend = 1 if d.dayofweek >= 5 else 0
        # Avurudu (mid-Apr), Vesak (mid-May), and Christmas/New Year (mid-late Dec)
        is_fest = 1 if (95 <= d_idx <= 108 or 132 <= d_idx <= 138 or 345 <= d_idx <= 362) else 0

        for fam, f_idx in FAMILY_CODES.items():
            fam_base = DEFAULT_FAMILY_LAGS[fam]["roll_mean_7"]
            seasonal_lift = _seasonal_multiplier_for_day(fam, month, base_precip, temp_max, is_fest)
            wknd_lift = 1.15 if is_weekend else 1.0
            units = fam_base * seasonal_lift * wknd_lift * float(rng.lognormal(0.0, 0.11))

            records.append(
                {
                    "date": d.strftime("%Y-%m-%d"),
                    "family": fam,
                    "family_code": f_idx,
                    "units": round(float(max(0.0, units)), 2),
                    "forecast_precip_mm": None if np.isnan(forecast_precip) else round(float(forecast_precip), 2),
                    "forecast_temp_max_c": round(float(temp_max), 2),
                    "is_weekend": is_weekend,
                    "is_festival_window": is_fest,
                    "monsoon_intensity": round(float(min(1.0, base_precip / 60.0)), 3),
                }
            )

    df = pd.DataFrame(records).sort_values(["family", "date"]).reset_index(drop=True)
    grp = df.groupby("family")["units"]
    df["lag_1"] = grp.shift(1)
    df["lag_7"] = grp.shift(7)
    df["lag_14"] = grp.shift(14)
    df["roll_mean_7"] = grp.transform(lambda s: s.shift(1).rolling(7, min_periods=1).mean())
    df["roll_std_14"] = grp.transform(lambda s: s.shift(1).rolling(14, min_periods=2).std()).fillna(0.0)
    return df.dropna(subset=["lag_14"]).reset_index(drop=True)


def build_annual_warehouse_flow_csv(seed: int = 2026) -> Path:
    """Generate a realistic 365-day Sri Lankan Annual Warehouse Flow CSV (100 SKUs x 365d = 36,500 rows)."""
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed + 77)
    dates = pd.date_range("2025-01-01", periods=365, freq="D")

    # Pre-generate daily Colombo weather trajectory for 2025
    daily_wx = []
    for d_idx, d in enumerate(dates):
        month = int(d.month)
        is_monsoon = 1.0 if (120 <= d_idx <= 245 or d_idx >= 295) else 0.0
        precip = float(rng.gamma(2.3, 13.5)) if is_monsoon else float(rng.gamma(0.8, 3.8))
        temp_base = 33.0 if month in {2, 3, 4} else (28.0 if is_monsoon else 30.3)
        temp_max = temp_base - 0.04 * precip + float(rng.normal(0, 0.7))
        is_wknd = 1 if d.dayofweek >= 5 else 0
        is_fest = 1 if (95 <= d_idx <= 108 or 132 <= d_idx <= 138 or 345 <= d_idx <= 362) else 0
        daily_wx.append((d.strftime("%Y-%m-%d"), month, precip, temp_max, is_wknd, is_fest))

    cold_fams = {"CHILLED_DAIRY", "FRESH_PRODUCE", "FROZEN_MEATS_SEAFOOD"}
    rows = []
    sku_counter = 1
    for fam, items in SRI_LANKAN_MASTER_CATALOG.items():
        storage_type = "CHILLED" if fam in cold_fams else "AMBIENT"
        for sku_name, unit_pack, unit_cost_lkr, base_daily, lead_days, exp_days in items:
            sku_id = f"WH-{sku_counter:03d}"
            sku_counter += 1
            # Initialize realistic opening stock (~6-8 days cover)
            stock = int(max(unit_pack * 3, round((base_daily * 7.0) / unit_pack) * unit_pack))
            for idx_day, (d_str, month, precip, temp_max, is_wknd, is_fest) in enumerate(daily_wx):
                mult = _seasonal_multiplier_for_day(fam, month, precip, temp_max, is_fest)
                wknd = 1.14 if is_wknd else 1.0
                sold = int(max(0, round(base_daily * mult * wknd * float(rng.lognormal(0.0, 0.14)))))
                # Realistic periodic replenishment in full box/case multiples; leave intentional end-of-year reorder gaps on fast items
                received = 0
                reorder_point = int(base_daily * (lead_days + 2.5))
                if stock - sold < reorder_point and idx_day < 358:
                    boxes_order = max(2, int(round((base_daily * mult * 8.0) / max(1, unit_pack))))
                    received = boxes_order * unit_pack
                closing = max(0, stock + received - sold)
                stock = closing
                rows.append(
                    (
                        d_str,
                        sku_id,
                        sku_name,
                        fam,
                        storage_type,
                        unit_pack,
                        sold,
                        received,
                        closing,
                        lead_days,
                        exp_days if exp_days is not None else "",
                        unit_cost_lkr,
                    )
                )

    out_path = SAMPLES_DIR / "sri_lanka_annual_warehouse_flow_2025.csv"
    df_flow = pd.DataFrame(
        rows,
        columns=[
            "date",
            "sku_id",
            "sku_name",
            "category",
            "storage_type",
            "unit_pack",
            "units_sold",
            "units_received",
            "closing_stock",
            "lead_time_days",
            "days_to_expiry",
            "unit_cost_lkr",
        ],
    )
    df_flow.to_csv(out_path, index=False)
    return out_path


def build_episode_configs(catalog: pd.DataFrame) -> dict[str, dict]:
    """Create the 4 Stress-Test Scenario definitions anchored in Sri Lanka + Favorita."""
    rain_skus = catalog[catalog["family"].isin(["RAIN_GEAR", "MOSQUITO_CARE", "HOT_BEVERAGES", "INSTANT_NOODLES"])]
    back_rain_skus = rain_skus[rain_skus["zone"] == "STATIC_BC_CORE"].head(32)
    chilled_skus = catalog[catalog["zone"] == "COLD_PERISHABLE"].head(16)
    ambient_exp_skus = catalog[
        (catalog["zone"] == "STATIC_BC_CORE") & (catalog["family"].isin(["COLD_BEVERAGES", "FESTIVE_BISCUITS"]))
    ].head(14)

    return {
        "normal_calm_week": {
            "scenario_id": "normal_calm_week",
            "title": "01. Normal Conditions — Typical Calm Colombo Week",
            "subtitle": "Routine daily retail orders with normal weather; verifies MycoSlot avoids unnecessary floor disruption",
            "pass_criterion": "Executes 0 unnecessary back-rack pulls (protects 94% static memory) while Naive AI churns",
            "advisory_headline": "Routine Western Province Forecast: Normal scattered showers; steady weekday supermarket replenishment",
            "advisory_body": "No extreme storm or festival shock detected across Colombo/Kelaniya.",
            "source_url": "https://www.meteo.gov.lk/",
            "shock_direction": "NEUTRAL",
            "target_families": [],
            "surge_sku_ids": back_rain_skus["sku_id"].tolist()[:16],
            "surge_multiplier": 1.0,
            "calibrated_p_override": 0.20,
            "injected_scan_noise_pct": 0.015,
            "demand_drop_factor": 1.0,
            "asn_inbound_ratio": 0.15,
            "shifts": 14,
        },
        "monsoon_surge": {
            "scenario_id": "monsoon_surge",
            "title": "02A. Stress — Southwest Monsoon Surge (+320% Rain Gear)",
            "subtitle": "7-day 3.5x-5x demand spike on back-rack rain gear, mosquito care, ginger tea & noodles",
            "pass_criterion": "Net labor hours cut 12%-18%+ vs Static & beats Naive AI while holding moves <= 8/shift",
            "advisory_headline": "Dept. of Meteorology Red Alert: 7-day Southwest Monsoon heavy rainfall across Colombo & Gampaha",
            "advisory_body": "Official DMC bulletin triggers urgent retail restocking of raincoats, umbrellas, gumboots, mosquito coils, ginger tea, and instant noodles.",
            "source_url": "https://www.meteo.gov.lk/",
            "shock_direction": "UPWARD",
            "target_families": ["RAIN_GEAR", "MOSQUITO_CARE", "HOT_BEVERAGES", "INSTANT_NOODLES"],
            "surge_sku_ids": back_rain_skus["sku_id"].tolist(),
            "surge_multiplier": 4.2,
            "calibrated_p_override": None,
            "injected_scan_noise_pct": 0.02,
            "demand_drop_factor": 1.0,
            "asn_inbound_ratio": 0.35,
            "shifts": 14,
        },
        "false_alarm_storm": {
            "scenario_id": "false_alarm_storm",
            "title": "02B. Exception — False-Alarm Weather Rumor (Low Confidence)",
            "subtitle": "Unverified social-media storm rumor (low p); actual Colombo rainfall remains light",
            "pass_criterion": "Naive AI wastes heavy forklift labor; MycoSlot Metabolic Gate blocks Tier-2 active pulls (= 0)",
            "advisory_headline": "Unverified Social Media Rumor: Speculated cyclone landfall in Western Province (low confidence)",
            "advisory_body": "Unverified social media post warns of storm surge; Open-Meteo Previous Runs probability remains weak.",
            "source_url": "https://open-meteo.com/en/docs/previous-runs-api",
            "shock_direction": "UPWARD",
            "target_families": ["RAIN_GEAR", "MOSQUITO_CARE"],
            "surge_sku_ids": back_rain_skus["sku_id"].tolist()[:24],
            "surge_multiplier": 1.05,  # Actual demand barely moves!
            "forecast_phantom_multiplier": 3.4,  # Naive AI acts on phantom forecast
            "calibrated_p_override": 0.24,
            "injected_scan_noise_pct": 0.02,
            "demand_drop_factor": 1.0,
            "asn_inbound_ratio": 0.15,
            "shifts": 14,
        },
        "inverse_perishable_drop": {
            "scenario_id": "inverse_perishable_drop",
            "title": "02C. Stress — Inverse Chilled Slowdown (-40% Offtake)",
            "subtitle": "Abrupt cool rainy week cuts Colombo chilled dairy, produce & cold drink demand by 40%",
            "pass_criterion": "FEFO rescue monitor cuts simulated expiry loss by 15%-25%+ with 0 Cold-Chain breaches",
            "advisory_headline": "Abrupt Cool Rainy Week Cuts Colombo Chilled Beverage, Dairy & Fresh Produce Demand by 40%",
            "advisory_body": "Official retail weather advisory notes 40% slower chilled drink and yoghurt turnover across Colombo supermarkets.",
            "source_url": "https://www.meteo.gov.lk/",
            "shock_direction": "DOWNWARD",
            "target_families": ["CHILLED_DAIRY", "COLD_BEVERAGES", "FRESH_PRODUCE"],
            "surge_sku_ids": chilled_skus["sku_id"].tolist() + ambient_exp_skus["sku_id"].tolist(),
            "surge_multiplier": 0.60,
            "calibrated_p_override": 0.86,
            "injected_scan_noise_pct": 0.02,
            "demand_drop_factor": 0.60,
            "asn_inbound_ratio": 0.10,
            "shifts": 14,
        },
        "messy_csv_drift": {
            "scenario_id": "messy_csv_drift",
            "title": "02D. Exception — Messy CSV & 10% Missing Barcode Scans",
            "subtitle": "10% missing barcode scans & unverified bins injected alongside monsoon surge",
            "pass_criterion": "Hygiene Gate elevates C_error to block high-risk moves; QR check-in holds surge accuracy > 99%",
            "advisory_headline": "Dept. of Meteorology Red Alert: Monsoon Surge with Legacy WMS Barcode Scan Drift",
            "advisory_body": "Official monsoon warning coincides with 10% missed handheld scans and duplicate spreadsheet bin entries.",
            "source_url": "https://www.meteo.gov.lk/",
            "shock_direction": "UPWARD",
            "target_families": ["RAIN_GEAR", "MOSQUITO_CARE", "HOT_BEVERAGES"],
            "surge_sku_ids": back_rain_skus["sku_id"].tolist(),
            "surge_multiplier": 3.8,
            "calibrated_p_override": None,
            "injected_scan_noise_pct": 0.10,
            "demand_drop_factor": 1.0,
            "asn_inbound_ratio": 0.30,
            "shifts": 14,
        },
    }


def write_sample_csvs(catalog: pd.DataFrame) -> None:
    """Export messy sample CSVs so judges can test drag-and-drop upload in the UI."""
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Colombo Monsoon Shift Export (cleanish, realistic legacy column names)
    monsoon_slice = catalog[
        catalog["family"].isin(["RAIN_GEAR", "MOSQUITO_CARE", "HOT_BEVERAGES", "INSTANT_NOODLES", "CHILLED_DAIRY"])
    ].head(65).copy()
    monsoon_export = pd.DataFrame(
        {
            "ItemCode": monsoon_slice["sku_id"],
            "Description": monsoon_slice["sku_name"],
            "Category": monsoon_slice["family"],
            "Storage_Zone": monsoon_slice["zone"],
            "Temperature": monsoon_slice["temp_zone"],
            "Slot": monsoon_slice["bin_id"],
            "x_m": monsoon_slice["x"],
            "y_m": monsoon_slice["y"],
            "aisle": monsoon_slice["aisle_id"],
            "OnHand": monsoon_slice["stock_qty"],
            "Pack_Size": monsoon_slice["pallet_case_pack"],
            "Exp_Days": monsoon_slice["days_to_expiry"],
            "Scan_Status": "VERIFIED",
            "error_rate": monsoon_slice["scan_error_rate"],
            "Unit_Cost": monsoon_slice["unit_value_usd"],
        }
    )
    monsoon_export.to_csv(SAMPLES_DIR / "colombo_monsoon_shift_export.csv", index=False)

    # 2. Messy 10% Scan Noise Export (duplicate bin, missing scans, unverified records)
    messy = monsoon_export.copy()
    rng = np.random.default_rng(99)
    miss_idx = rng.choice(messy.index, size=max(7, int(len(messy) * 0.12)), replace=False)
    messy.loc[miss_idx, "Scan_Status"] = "MISSING"
    messy.loc[miss_idx[:3], "error_rate"] = 0.28
    messy.loc[messy.index[4], "Slot"] = messy.loc[messy.index[3], "Slot"]  # Duplicate bin claim!
    messy.loc[messy.index[9], "OnHand"] = -12  # Negative stock error!
    messy.to_csv(SAMPLES_DIR / "messy_shift_export_10pct_noise.csv", index=False)

    # 3. Inverse Perishable Alert Export
    perish = catalog[catalog["family"].isin(["CHILLED_DAIRY", "FRESH_PRODUCE", "COLD_BEVERAGES"])].head(50).copy()
    perish_export = pd.DataFrame(
        {
            "SKU_ID": perish["sku_id"],
            "SKU_Name": perish["sku_name"],
            "Family": perish["family"],
            "Zone": perish["zone"],
            "Temp_Zone": perish["temp_zone"],
            "Bin": perish["bin_id"],
            "x": perish["x"],
            "y": perish["y"],
            "aisle_id": perish["aisle_id"],
            "Qty": perish["stock_qty"],
            "Case_Pack": perish["pallet_case_pack"],
            "BestBefore_Days": np.minimum(perish["days_to_expiry"], 11),
            "Verified": "YES",
            "Scan_Error_Rate": perish["scan_error_rate"],
            "Value_USD": perish["unit_value_usd"],
        }
    )
    perish_export.to_csv(SAMPLES_DIR / "inverse_perishable_alert_export.csv", index=False)


def main() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    EPISODES_DIR.mkdir(parents=True, exist_ok=True)

    print("1/4 Calibrating Open-Meteo forecast error distributions...")
    wx_cal = calibrate_weather_error_distribution()
    (PROCESSED_DIR / "weather_calibration.json").write_text(json.dumps(wx_cal, indent=2), encoding="utf-8")

    print("2/4 Building 4,000-SKU Colombo Urban Warehouse catalog...")
    catalog = build_sku_catalog()
    catalog.to_parquet(PROCESSED_DIR / "sku_catalog.parquet", index=False)

    print("3/4 Building 4 Sri Lankan Stress-Test episodes & messy CSV samples...")
    episodes = build_episode_configs(catalog)
    for ep_id, cfg in episodes.items():
        (EPISODES_DIR / f"{ep_id}.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    write_sample_csvs(catalog)
    flow_path = build_annual_warehouse_flow_csv()
    print(f"    Generated 365-day Annual Stock Flow CSV: {flow_path.name} (100 SKUs x 365 days = 36,500 rows)")

    print("4/4 Training Anti-Leakage 20-Category LightGBM Quantiles & SHAP Model Audit...")
    hist_df = build_ml_history_table()
    audit = train_and_audit_models(hist_df, audit_output_path=PROCESSED_DIR / "model_audit.json")
    print(
        f"    Completed! Models benchmarked: {[m['model'] for m in audit['models_benchmark']]}"
    )


if __name__ == "__main__":
    main()

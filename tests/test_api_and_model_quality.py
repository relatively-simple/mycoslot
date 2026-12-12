"""Comprehensive Model Quality, Calibration, Error-Handling & Multi-Profile API Tests."""

import json
from pathlib import Path
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.db.database import get_layout_templates, reset_inventory_from_parquet, save_layout
from backend.sensing.forecaster import predict_live_family_forecasts
from backend.sensing.llm_surroundings_agent import set_gemini_api_key


ROOT_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT_DIR / "data" / "processed" / "models"
AUDIT_PATH = ROOT_DIR / "data" / "processed" / "model_audit.json"


def test_optimized_lightgbm_weights_and_calibration():
    for fname in ("imputer.joblib", "lgb_q20.joblib", "lgb_q50.joblib", "lgb_q85.joblib", "calibration.json"):
        assert (MODELS_DIR / fname).exists(), f"Missing trained model artifact: {fname}"

    audit = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
    bench = {m["model"]: m for m in audit["models_benchmark"]}
    lgb_wape = bench["LightGBM Q50 (MycoSlot)"]["wape_pct"]
    naive_wape = bench["Seasonal Naive (Lag-7)"]["wape_pct"]
    ridge_wape = bench["Ridge GLM (Log-Linear)"]["wape_pct"]

    assert lgb_wape < 15.0
    assert lgb_wape < naive_wape * 0.6
    assert lgb_wape < ridge_wape * 0.6

    cov = audit["quantile_calibration"]["empirical_coverage"]
    assert 80.0 <= cov["q85_target_85pct"] <= 90.0
    assert "q50" in audit.get("selected_hyperparameters", {})

    # Check live inference non-crossing quantile guarantees across all 10 families
    live_wx = [{"date": f"D+{i}", "precip_mm": 28.0 if i > 1 else 2.0, "temp_max_c": 29.0} for i in range(12)]
    fc = predict_live_family_forecasts(live_wx)
    assert len(fc) == 10
    for fam_info in fc.values():
        assert fam_info["q20_daily_units"] <= fam_info["q50_daily_units"] <= fam_info["q85_daily_units"]


def test_api_error_handling_and_security():
    client = TestClient(app)

    # 1. Invalid grid shape -> 400
    r_bad_shape = client.post("/api/layout", json={"grid": [["EMPTY"]]})
    assert r_bad_shape.status_code == 400

    # 2. Invalid cell type -> 400
    tpl = get_layout_templates()[0]["grid"]
    bad_grid = [row[:] for row in tpl]
    bad_grid[5][5] = "INVALID_ZONE"
    r_bad_cell = client.post("/api/layout", json={"grid": bad_grid})
    assert r_bad_cell.status_code == 400

    # 3. Unknown SKU scan -> 404; invalid action -> 422
    assert client.post("/api/qr/scan", json={"sku_id": "NO-SUCH-SKU", "action": "RECEIVE", "qty": 5}).status_code == 404
    assert client.post("/api/qr/scan", json={"sku_id": "LK-B-3000", "action": "INVALID", "qty": 5}).status_code == 422

    # 4. Non-existent recommendation -> 404
    assert client.post("/api/recommendations/999999/apply").status_code == 404

    # 5. Gemini API key configuration never exposes raw secret back
    secret = "test-secret-key-do-not-leak-123"
    r_set = client.post("/api/ai/config", json={"gemini_api_key": secret})
    assert r_set.status_code == 200
    assert r_set.json()["gemini_configured"] is True
    r_get = client.get("/api/ai/config")
    assert r_get.status_code == 200
    assert secret not in r_get.text
    set_gemini_api_key("")


def test_all_weather_profiles_and_locations():
    client = TestClient(app)
    profiles = ["live", "rain_today_only", "approaching_monsoon", "sustained_heatwave", "cool_wet_slowdown"]
    for prof in profiles:
        r = client.post("/api/plan", json={"location_id": "colombo_kelaniya", "weather_profile": prof})
        assert r.status_code == 200
        data = r.json()
        assert data["trip_plan"]["summary"]["aisle_conflicts"] == 0
        assert data["trip_plan"]["summary"]["batched_door_openings"] <= 4
        assert "shelf_model" in data["layout_grid"]
        assert "intake_adjustments" in data["ai_surroundings"]

    # Ensure standard state stays ready for fresh-user demo checks
    r_reset = client.post("/api/setup/reset")
    assert r_reset.status_code == 200
    reset_data = r_reset.json()
    assert reset_data["layout_grid"]["setup_complete"] is False
    assert reset_data["summary_kpis"]["total_scans_logged"] == 0
    assert reset_data["summary_kpis"]["total_skus_monitored"] == 4000

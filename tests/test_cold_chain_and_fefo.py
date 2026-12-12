"""Tests for Cold-Chain Partitioning and FEFO Perishable Rescue."""

from backend.solver.metabolic_milp import CandidateSKU, solve_metabolic_gate
from backend.solver.perishable_fefo import evaluate_perishables_and_reorders


def test_chilled_skus_never_enter_ambient_elastic_surge_zone():
    chilled = CandidateSKU(
        sku_id="LK-C-2001",
        sku_name="Ambewela Fresh Milk 1L",
        family="CHILLED_DAIRY",
        zone="COLD_PERISHABLE",
        temp_zone="CHILLED",
        bin_id="COLD-01-01",
        aisle_id=0,
        x=20.0,
        y=60.0,
        p_i=0.95,
        delta_t_pick_hours=5.0,
        has_arriving_asn=True,
        c_error=0.1,
        quarantined=False,
        already_in_surge=False,
        predicted_daily_demand=40.0,
    )
    res = solve_metabolic_gate(candidates=[chilled], occupied_bays=[])
    assert res["tier1_count"] == 0
    assert res["active_moves_count"] == 0
    assert res["ledger"][0]["decision"] == "BLOCKED_COLD_CHAIN"


def test_fefo_monitor_flags_expiring_stock_on_inverse_drop():
    items = [
        {
            "sku_id": "LK-C-2002",
            "sku_name": "Set Yoghurt 8-Pack",
            "family": "CHILLED_DAIRY",
            "temp_zone": "CHILLED",
            "bin_id": "COLD-02-01",
            "stock_qty": 180,
            "days_to_expiry": 6,
            "predicted_daily_demand": 10.0,
            "q85_daily_demand": 13.0,
            "lead_time_days": 2,
            "on_order_qty": 20,
            "surge_factor": 0.6,
        }
    ]
    out = evaluate_perishables_and_reorders(items, shock_direction="DOWNWARD")
    assert len(out["fefo_rescue_alerts"]) == 1
    assert out["fefo_rescue_alerts"][0]["units_at_risk"] > 0

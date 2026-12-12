"""Tests for the P. velutina Metabolic Cost-Gate 0-1 MILP Solver."""

from backend.simulator.grid import SurgeBaySlot
from backend.solver.metabolic_milp import CandidateSKU, solve_metabolic_gate


def _make_candidate(
    sku_id: str,
    p_i: float = 0.85,
    delta_t: float = 1.8,
    temp_zone: str = "AMBIENT",
    has_asn: bool = False,
    quarantined: bool = False,
    aisle_id: int = 6,
) -> CandidateSKU:
    return CandidateSKU(
        sku_id=sku_id,
        sku_name=f"Sri Lankan SKU {sku_id}",
        family="RAIN_GEAR" if temp_zone == "AMBIENT" else "CHILLED_DAIRY",
        zone="STATIC_BC_CORE" if temp_zone == "AMBIENT" else "COLD_PERISHABLE",
        temp_zone=temp_zone,
        bin_id=f"A{aisle_id:02d}-R01-L1",
        aisle_id=aisle_id,
        x=82.0,
        y=55.0,
        p_i=p_i,
        delta_t_pick_hours=delta_t,
        has_arriving_asn=has_asn,
        c_error=0.35 if not quarantined else 7.0,
        quarantined=quarantined,
        already_in_surge=False,
        predicted_daily_demand=25.0,
    )


def test_milp_enforces_max_8_active_moves_and_60_bay_cap():
    candidates = [_make_candidate(f"SKU-{i}", has_asn=False) for i in range(20)]
    res = solve_metabolic_gate(candidates=candidates, occupied_bays=[], max_moves_per_shift=8)
    assert res["active_moves_count"] <= 8
    assert len(res["tier2_moves"]) == 8
    assert res["projected_surge_occupancy"] <= 60


def test_milp_blocks_low_confidence_false_alarms():
    candidates = [_make_candidate(f"RUMOR-{i}", p_i=0.22, delta_t=1.2) for i in range(10)]
    res = solve_metabolic_gate(candidates=candidates, occupied_bays=[], tau=4.0)
    assert res["active_moves_count"] == 0
    assert len(res["tier2_moves"]) == 0


def test_milp_active_cord_reabsorption_evicts_stalled_bay():
    stalled = [
        SurgeBaySlot(
            bay_id=f"SURGE-{i+1:02d}",
            x=14.0,
            y=10.0,
            sku_id=f"OLD-{i}",
            sku_name=f"Old SKU {i}",
            ttl_shifts_left=1,
            stalled=True,
        )
        for i in range(60)
    ]
    candidates = [_make_candidate("NEW-SURGE-1", p_i=0.92, delta_t=3.0, has_asn=True)]
    res = solve_metabolic_gate(candidates=candidates, occupied_bays=stalled, max_moves_per_shift=8)
    assert len(res["evictions"]) >= 1
    assert res["projected_surge_occupancy"] <= 60

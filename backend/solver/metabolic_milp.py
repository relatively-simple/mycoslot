"""Mycelium Metabolic Cost-Gate Optimizer (0-1 MILP via scipy.optimize.milp).

Translates Phanerochaete velutina foraging economics into a deterministic,
auditable warehouse slotting gate:
- Tier 1 (Opportunistic Inbound): Routes arriving supplier pallets of surging
  SKUs straight into the 6% Elastic Surge Zone (C_move ~ $0).
- Tier 2 (Cost-Gated Active Pull): Pulls existing back-rack pallets only if
  Net Gain = (p * delta_T_pick * c_labor) - (C_move + C_congestion + C_error) > tau.
- Active Cord Reabsorption: Evicts stalled surge pallets only when incoming
  high-ROI SKUs justify C_evict + tau.
- Enforces hard constraints: <= 8 active moves/shift, <= 60 surge bays (480 m2),
  zero cold-chain breaches (CHILLED SKUs blocked from ambient surge), and
  quarantine of high scan-error SKUs.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any
import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from backend.simulator.grid import SURGE_ZONE_CAPACITY_BAYS, SurgeBaySlot


logger = logging.getLogger(__name__)


@dataclass
class CandidateSKU:
    """Candidate SKU evaluated by the Metabolic Cost Gate for a shift."""

    sku_id: str
    sku_name: str
    family: str
    zone: str
    temp_zone: str
    bin_id: str
    aisle_id: int
    x: float
    y: float
    p_i: float
    delta_t_pick_hours: float
    has_arriving_asn: bool
    c_error: float
    quarantined: bool
    already_in_surge: bool
    predicted_daily_demand: float
    pallet_case_pack: int = 48


def solve_metabolic_gate(
    candidates: list[CandidateSKU],
    occupied_bays: list[SurgeBaySlot],
    c_labor: float = 15.0,
    tau: float = 4.0,
    c_move_tier2: float = 3.0,
    c_move_tier1: float = 0.0,
    c_congestion_base: float = 0.65,
    aisle_excess_penalty: float = 1.50,
    c_evict: float = 3.0,
    max_moves_per_shift: int = 8,
    surge_capacity_bays: int = SURGE_ZONE_CAPACITY_BAYS,
) -> dict[str, Any]:
    """Solve joint Tier-1, Tier-2, and eviction decisions via 0-1 MILP (<30 ms)."""
    t0 = time.perf_counter()
    n = len(candidates)
    evictable_bays = [b for b in occupied_bays if b.stalled or b.ttl_shifts_left <= 1]
    m = len(evictable_bays)

    if n == 0:
        return {
            "tier1_moves": [],
            "tier2_moves": [],
            "evictions": [],
            "ledger": [],
            "active_moves_count": 0,
            "tier1_count": 0,
            "projected_surge_occupancy": len(occupied_bays),
            "total_net_gain_usd": 0.0,
            "solver_time_ms": 0.0,
            "solver_optimal": True,
            "solver_status": "TRIVIAL_EMPTY",
        }

    # Unique aisles among candidates for joint aisle-congestion soft penalty
    aisles = sorted({c.aisle_id for c in candidates})
    aisle_to_idx = {a: idx for idx, a in enumerate(aisles)}
    k_aisles = len(aisles)

    # Variable layout:
    # [0 .. n-1]             : x1[i] (Tier 1 Inbound, binary)
    # [n .. 2n-1]            : x2[i] (Tier 2 Active Pull, binary)
    # [2n .. 2n+m-1]         : evict[j] (Evict stalled bay j, binary)
    # [2n+m .. 2n+m+k-1]     : cong_excess[a] (Extra active moves in aisle a > 2, integer >= 0)
    num_vars = 2 * n + m + k_aisles

    c_obj = np.zeros(num_vars, dtype=float)
    lb = np.zeros(num_vars, dtype=float)
    ub = np.ones(num_vars, dtype=float)
    integrality = np.ones(num_vars, dtype=int)

    # Set bounds for aisle excess integer slack variables
    for a_idx in range(k_aisles):
        var_idx = 2 * n + m + a_idx
        ub[var_idx] = float(max_moves_per_shift)
        c_obj[var_idx] = aisle_excess_penalty  # Minimize -> positive cost in minimization

    # Track per-SKU deterministic pre-gate status for transparent ledger
    pre_status: dict[str, dict[str, Any]] = {}

    for i, cand in enumerate(candidates):
        gross_savings = cand.p_i * cand.delta_t_pick_hours * c_labor
        net_t1 = gross_savings - (c_move_tier1 + cand.c_error)
        net_t2 = gross_savings - (c_move_tier2 + c_congestion_base + cand.c_error)

        allow_t1 = True
        allow_t2 = True
        block_reason = "ELIGIBLE"

        if cand.temp_zone == "CHILLED" or cand.zone == "COLD_PERISHABLE":
            allow_t1 = False
            allow_t2 = False
            block_reason = "BLOCKED_COLD_CHAIN"
        elif cand.quarantined:
            allow_t1 = False
            allow_t2 = False
            block_reason = "BLOCKED_HIGH_SCAN_ERROR"
        elif cand.already_in_surge or cand.zone == "STATIC_FAST_A":
            allow_t1 = False
            allow_t2 = False
            block_reason = "ALREADY_NEAR_DISPATCH"
        else:
            if not cand.has_arriving_asn or net_t1 <= max(0.5, 0.4 * tau):
                allow_t1 = False
            if net_t2 <= tau:
                allow_t2 = False
                if not allow_t1:
                    block_reason = "BLOCKED_BELOW_TAU"

        if not allow_t1:
            ub[i] = 0.0
        if not allow_t2:
            ub[n + i] = 0.0

        # scipy.optimize.milp minimizes c_obj @ x -> negate net gain to maximize
        c_obj[i] = -(net_t1 + 0.05)  # Tiny tie-break preference for zero-cost Tier 1 inbound
        c_obj[n + i] = -net_t2

        pre_status[cand.sku_id] = {
            "sku_id": cand.sku_id,
            "sku_name": cand.sku_name,
            "family": cand.family,
            "temp_zone": cand.temp_zone,
            "source_bin": cand.bin_id,
            "aisle_id": cand.aisle_id,
            "p_i": round(cand.p_i, 3),
            "delta_t_pick_hours": round(cand.delta_t_pick_hours, 3),
            "gross_savings_usd": round(gross_savings, 2),
            "c_move_t2_usd": round(c_move_tier2, 2),
            "c_congestion_usd": round(c_congestion_base, 2),
            "c_error_usd": round(cand.c_error, 2),
            "net_gain_t1_usd": round(net_t1, 2),
            "net_gain_t2_usd": round(net_t2, 2),
            "tau_usd": round(tau, 2),
            "has_arriving_asn": cand.has_arriving_asn,
            "pre_block_reason": block_reason,
        }

    # Eviction costs
    for j in range(m):
        c_obj[2 * n + j] = c_evict

    # Build linear constraints
    rows_A = []
    lb_c = []
    ub_c = []

    # 1. Mutual exclusion: x1[i] + x2[i] <= 1
    for i in range(n):
        row = np.zeros(num_vars, dtype=float)
        row[i] = 1.0
        row[n + i] = 1.0
        rows_A.append(row)
        lb_c.append(-np.inf)
        ub_c.append(1.0)

    # 2. Active Move Cap: sum(x2) + sum(evict) <= max_moves_per_shift
    row_moves = np.zeros(num_vars, dtype=float)
    row_moves[n : 2 * n] = 1.0
    row_moves[2 * n : 2 * n + m] = 1.0
    rows_A.append(row_moves)
    lb_c.append(-np.inf)
    ub_c.append(float(max_moves_per_shift))

    # 3. Surge Zone Capacity: sum(x1 + x2) - sum(evict) <= surge_capacity_bays - len(occupied_bays)
    available_bays = surge_capacity_bays - len(occupied_bays)
    row_cap = np.zeros(num_vars, dtype=float)
    row_cap[0 : 2 * n] = 1.0
    row_cap[2 * n : 2 * n + m] = -1.0
    rows_A.append(row_cap)
    lb_c.append(-np.inf)
    ub_c.append(float(available_bays))

    # 4. Joint aisle congestion: sum_{i in aisle a} x2[i] - cong_excess[a] <= 2
    for aisle_id, a_idx in aisle_to_idx.items():
        row_aisle = np.zeros(num_vars, dtype=float)
        for i, cand in enumerate(candidates):
            if cand.aisle_id == aisle_id:
                row_aisle[n + i] = 1.0
        row_aisle[2 * n + m + a_idx] = -1.0
        rows_A.append(row_aisle)
        lb_c.append(-np.inf)
        ub_c.append(2.0)

    A_mat = np.vstack(rows_A)
    constraints = LinearConstraint(A_mat, lb_c, ub_c)
    bounds = Bounds(lb, ub)

    res = milp(c=c_obj, integrality=integrality, bounds=bounds, constraints=constraints)
    solver_optimal = bool(res.success and res.x is not None)
    solver_status = "OPTIMAL" if solver_optimal else f"FALLBACK_STATUS_{getattr(res, 'status', -1)}"
    if not solver_optimal:
        logger.error(
            "Metabolic MILP solver failed (status=%s): %s",
            getattr(res, "status", "unknown"),
            getattr(res, "message", ""),
        )

    tier1_moves: list[dict[str, Any]] = []
    tier2_moves: list[dict[str, Any]] = []
    evictions: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []

    sol = res.x if solver_optimal else np.zeros(num_vars, dtype=float)

    for j, bay in enumerate(evictable_bays):
        if sol[2 * n + j] > 0.5:
            evictions.append(
                {
                    "bay_id": bay.bay_id,
                    "evicted_sku_id": bay.sku_id,
                    "evicted_sku_name": bay.sku_name,
                    "reason": "Active Cord Reabsorption (stalled bay cleared for higher-ROI surge)",
                }
            )

    total_net_gain = 0.0
    for i, cand in enumerate(candidates):
        entry = dict(pre_status[cand.sku_id])
        chosen_t1 = sol[i] > 0.5
        chosen_t2 = sol[n + i] > 0.5

        if chosen_t1:
            entry["decision"] = "APPROVED_TIER1_INBOUND"
            entry["net_gain_selected_usd"] = entry["net_gain_t1_usd"]
            tier1_moves.append(entry)
            total_net_gain += entry["net_gain_t1_usd"]
        elif chosen_t2:
            entry["decision"] = "APPROVED_TIER2_PULL"
            entry["net_gain_selected_usd"] = entry["net_gain_t2_usd"]
            tier2_moves.append(entry)
            total_net_gain += entry["net_gain_t2_usd"]
        else:
            if not solver_optimal and entry["pre_block_reason"] == "ELIGIBLE":
                entry["decision"] = "SOLVER_FALLBACK_HOLD"
            elif entry["pre_block_reason"] == "ELIGIBLE":
                entry["decision"] = "BLOCKED_CAP_OR_BAY_LIMIT"
            else:
                entry["decision"] = entry["pre_block_reason"]
            entry["net_gain_selected_usd"] = 0.0
        ledger.append(entry)

    # Subtract eviction & excess congestion costs from total net gain
    total_net_gain -= len(evictions) * c_evict
    for a_idx in range(k_aisles):
        total_net_gain -= float(round(sol[2 * n + m + a_idx])) * aisle_excess_penalty

    # Sort ledger cleanly: approved first, then by highest net gain
    decision_rank = {
        "APPROVED_TIER1_INBOUND": 0,
        "APPROVED_TIER2_PULL": 1,
        "BLOCKED_CAP_OR_BAY_LIMIT": 2,
        "BLOCKED_BELOW_TAU": 3,
        "BLOCKED_COLD_CHAIN": 4,
        "BLOCKED_HIGH_SCAN_ERROR": 5,
        "ALREADY_NEAR_DISPATCH": 6,
    }
    ledger.sort(key=lambda r: (decision_rank.get(r["decision"], 9), -r["net_gain_t2_usd"]))

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "tier1_moves": tier1_moves,
        "tier2_moves": tier2_moves,
        "evictions": evictions,
        "ledger": ledger,
        "active_moves_count": len(tier2_moves) + len(evictions),
        "tier1_count": len(tier1_moves),
        "projected_surge_occupancy": len(occupied_bays) - len(evictions) + len(tier1_moves) + len(tier2_moves),
        "total_net_gain_usd": round(total_net_gain, 2),
        "solver_time_ms": elapsed_ms,
        "solver_optimal": solver_optimal,
        "solver_status": solver_status,
    }

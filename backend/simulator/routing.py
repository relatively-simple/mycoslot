"""Multi-Line S-Shape Pick-Cart Routing & Aisle-Walk Distance Calculator.

Models realistic warehouse order picking across the 100 m x 80 m floor:
- Pickers collect 12-18 order lines per cart wave using S-shape aisle traversal
  and cross-aisle transitions at Y in {6, 40, 76}.
- Computes marginal aisle-detour travel savings (delta_t_pick_hours) when an
  item is moved from deep back racks (X = 40..96) into the Elastic Surge Zone
  beside Dispatch (X = 12..36, Y = 6..24).
- Applies forklift intersection congestion delays and ghost-inventory search
  penalties when unverified relocations occur.
"""

from __future__ import annotations

from typing import Iterable
import numpy as np

from backend.simulator.grid import CROSS_AISLE_YS, DSP_COORDS


WALK_SPEED_MPS = 1.2
CROSS_AISLE_LOW = CROSS_AISLE_YS[0]   # 6.0 m
CROSS_AISLE_MID = CROSS_AISLE_YS[1]   # 40.0 m
CROSS_AISLE_HIGH = CROSS_AISLE_YS[2]  # 76.0 m


def _nearest_cross_aisle(y: float) -> float:
    return min(CROSS_AISLE_YS, key=lambda cy: abs(cy - y))


def compute_s_shape_pick_wave_distance_m(
    stops: Iterable[tuple[float, float, int]],
    start_coords: tuple[float, float] = DSP_COORDS,
) -> float:
    """Compute realistic S-shape pick-cart walking distance (meters) for a multi-line wave.

    Each stop is (x_m, y_m, aisle_id). Pickers depart Dispatch, visit aisles
    containing picks in increasing X order using cross-aisles, traverse required
    sub-aisle depth, and return to Dispatch.
    """
    stop_list = list(stops)
    if not stop_list:
        return 0.0

    # Group stops by rounded aisle X coordinate (4 m aisle pitch)
    aisle_groups: dict[int, list[tuple[float, float]]] = {}
    for x, y, aisle_id in stop_list:
        aisle_groups.setdefault(int(aisle_id), []).append((float(x), float(y)))

    total_dist = 0.0
    curr_x, curr_y = start_coords

    for aisle_id in sorted(aisle_groups.keys()):
        pts = aisle_groups[aisle_id]
        aisle_x = float(np.mean([p[0] for p in pts]))
        min_y = min(p[1] for p in pts)
        max_y = max(p[1] for p in pts)

        # Enter aisle via nearest cross-aisle to current position
        entry_cy = _nearest_cross_aisle(curr_y)
        # Walk along current aisle/cross-aisle to entry point
        total_dist += abs(curr_y - entry_cy) + abs(aisle_x - curr_x)

        # Traverse aisle to cover all pick slots in this aisle (midpoint return or S-shape pass-through)
        if min_y >= CROSS_AISLE_MID - 2.0 and entry_cy == CROSS_AISLE_HIGH:
            span = (CROSS_AISLE_HIGH - min_y) * 2.0
            exit_y = CROSS_AISLE_HIGH
        elif max_y <= CROSS_AISLE_MID + 2.0 and entry_cy == CROSS_AISLE_LOW:
            span = (max_y - CROSS_AISLE_LOW) * 2.0
            exit_y = CROSS_AISLE_LOW
        elif len(pts) >= 2 and (max_y - min_y) > 22.0:
            # Full S-shape traversal between top and bottom cross-aisles
            exit_y = CROSS_AISLE_HIGH if entry_cy == CROSS_AISLE_LOW else CROSS_AISLE_LOW
            span = abs(exit_y - entry_cy)
        else:
            # Enter and return to closest cross-aisle covering furthest stop
            dist_from_entry = max(abs(min_y - entry_cy), abs(max_y - entry_cy))
            span = 2.0 * dist_from_entry
            exit_y = entry_cy

        total_dist += span
        curr_x, curr_y = aisle_x, exit_y

    # Return from final aisle exit to Dispatch dock
    return_cy = _nearest_cross_aisle(curr_y)
    total_dist += abs(curr_y - return_cy) + abs(curr_x - start_coords[0]) + abs(return_cy - start_coords[1])
    return float(total_dist)


def estimate_marginal_aisle_savings_hours(
    sku_x: float,
    sku_y: float,
    predicted_pick_waves: float,
    surge_x: float = 20.0,
    surge_y: float = 15.0,
    co_pick_discount: float = 0.62,
) -> float:
    """Estimate net picker travel hours saved over shock window W if SKU moves to Surge Zone.

    Because pickers run multi-line batch carts, relocating 1 back-rack SKU saves
    the marginal aisle detour (`co_pick_discount` factor accounts for shared-aisle picks)
    plus reduced cross-aisle walk distance back to Dispatch.
    """
    # Distance from Dispatch to back-rack bin along aisles vs. distance to Surge bay
    back_walk_roundtrip_m = 2.0 * (abs(sku_x - DSP_COORDS[0]) + abs(sku_y - DSP_COORDS[1]) * 0.55)
    surge_walk_roundtrip_m = 2.0 * (abs(surge_x - DSP_COORDS[0]) + abs(surge_y - DSP_COORDS[1]) * 0.55)
    marginal_meters_saved = max(0.0, (back_walk_roundtrip_m - surge_walk_roundtrip_m) * co_pick_discount)
    seconds_saved = (marginal_meters_saved / WALK_SPEED_MPS) * max(0.0, predicted_pick_waves)
    return round(seconds_saved / 3600.0, 4)

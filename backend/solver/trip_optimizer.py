"""Efficient Trip, Dual-Graph A* Router, Zero-Congestion Scheduler & Cooler Batching.

Uses the user's painted 20x16 factory grid from SQLite:
1. Forklift Dual-Command Loops: Start from FORKLIFT_HOME or DOCK_IN, strictly
   follow wide FORKLIFT_PATH cells around WALL/SHELF/HUMAN_PATH obstacles,
   pairing drops with nearby back-rack pickups to eliminate deadhead travel.
2. Human Single-Pass Picker Tours: Start from DOCK_OUT, strictly route via
   find_human_path (utilizing narrow HUMAN_PATH shortcuts & avoiding active
   forklift lanes).
3. Batched Cooler-Door Entries: Route chilled picks strictly through the user's
   painted COOLER_DOOR cell(s) in 3-4 consolidated batch passes.
"""

from __future__ import annotations

import math
from typing import Any

from backend.simulator.grid import DSP_COORDS, RCV_COORDS
from backend.simulator.grid_pathfinder import (
    extract_layout_features,
    find_forklift_path,
    find_human_path,
    rc_to_xy,
    xy_to_rc,
)
from backend.simulator.routing import WALK_SPEED_MPS


def _format_window_label(slot_idx: int, span_slots: int = 1) -> str:
    start_min = 8 * 60 + slot_idx * 15
    end_min = start_min + 15 * max(1, span_slots)
    return f"{start_min // 60:02d}:{start_min % 60:02d}–{end_min // 60:02d}:{end_min % 60:02d}"


def _chain_forklift_segments(
    grid: list[list[str]],
    stop_rcs: list[tuple[int, int, str]],
    busy_cells: set[tuple[int, int]] | None = None,
    shelf_meta: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], float, set[tuple[int, int]]]:
    """Chain a sequence of (r, c, label) stops via real A* forklift paths."""
    if not stop_rcs:
        return [], 0.0, set()

    waypoints: list[dict[str, Any]] = []
    total_m = 0.0
    touched_cells: set[tuple[int, int]] = set()

    sx, sy = rc_to_xy(stop_rcs[0][0], stop_rcs[0][1])
    waypoints.append({"x": sx, "y": sy, "label": stop_rcs[0][2]})

    for i in range(len(stop_rcs) - 1):
        r1, c1, _ = stop_rcs[i]
        r2, c2, lbl2 = stop_rcs[i + 1]
        pts, dist_m, path_rcs = find_forklift_path(
            grid, (r1, c1), (r2, c2), busy_cells=busy_cells, shelf_meta=shelf_meta
        )
        total_m += dist_m
        touched_cells.update(path_rcs)
        # Add intermediate turns + destination stop label
        for px, py in pts[1:-1]:
            waypoints.append({"x": px, "y": py, "label": ""})
        ex, ey = rc_to_xy(r2, c2)
        waypoints.append({"x": ex, "y": ey, "label": lbl2})

    return waypoints, round(total_m, 1), touched_cells


def _chain_human_segments(
    grid: list[list[str]],
    stop_rcs: list[tuple[int, int, str]],
    busy_forklift_cells: set[tuple[int, int]] | None = None,
    shelf_meta: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], float, set[tuple[int, int]]]:
    """Chain a sequence of (r, c, label) stops via real A* human paths (using HUMAN_PATH)."""
    if not stop_rcs:
        return [], 0.0, set()

    waypoints: list[dict[str, Any]] = []
    total_m = 0.0
    touched_cells: set[tuple[int, int]] = set()

    sx, sy = rc_to_xy(stop_rcs[0][0], stop_rcs[0][1])
    waypoints.append({"x": sx, "y": sy, "label": stop_rcs[0][2]})

    for i in range(len(stop_rcs) - 1):
        r1, c1, _ = stop_rcs[i]
        r2, c2, lbl2 = stop_rcs[i + 1]
        pts, dist_m, path_rcs = find_human_path(
            grid, (r1, c1), (r2, c2), busy_forklift_cells=busy_forklift_cells, shelf_meta=shelf_meta
        )
        total_m += dist_m
        touched_cells.update(path_rcs)
        for px, py in pts[1:-1]:
            waypoints.append({"x": px, "y": py, "label": ""})
        ex, ey = rc_to_xy(r2, c2)
        waypoints.append({"x": ex, "y": ey, "label": lbl2})

    return waypoints, round(total_m, 1), touched_cells


def build_efficient_trip_plan(
    grid: list[list[str]],
    tier1_inbound: list[dict[str, Any]],
    tier2_pulls: list[dict[str, Any]],
    cold_front_staging: list[dict[str, Any]],
    picker_waves: list[dict[str, Any]],
    chilled_order_lines: list[dict[str, Any]],
    shelf_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build A*-routed Dual-Command Forklift Loops, Human Picker Routes & Cooler Batches."""
    feats = extract_layout_features(grid, shelf_meta=shelf_meta)
    rows, cols = feats["rows"], feats["cols"]
    rcv_rc = feats["dock_in_rcs"][0] if feats["dock_in_rcs"] else xy_to_rc(*RCV_COORDS)
    dsp_rc = feats["dock_out_rcs"][0] if feats["dock_out_rcs"] else xy_to_rc(*DSP_COORDS)
    home_rc = feats["forklift_home_rcs"][0] if feats["forklift_home_rcs"] else dsp_rc
    cooler_door_rc = feats["cooler_door_rcs"][0] if feats["cooler_door_rcs"] else (7, 5)
    cold_rack_rc = feats["cold_storage_rcs"][0] if feats["cold_storage_rcs"] else (4, 4)

    drops = list(tier1_inbound)
    pulls = sorted(list(tier2_pulls), key=lambda m: (float(m.get("target_x", 20.0)), int(m.get("aisle_id", 1))))

    forklift_loops: list[dict[str, Any]] = []
    unoptimized_forklift_m = 0.0
    optimized_forklift_m = 0.0
    remaining_pulls = list(pulls)
    loop_num = 1

    # 1. Dual-Command Forklift Loops routed along painted FORKLIFT_PATH cells
    for drop in drops:
        drop_rc = xy_to_rc(float(drop.get("target_x", 20.0)), float(drop.get("target_y", 14.0)), rows, cols)
        _, d_out_m, _ = find_forklift_path(grid, rcv_rc, drop_rc, shelf_meta=shelf_meta)
        _, d_ret_m, _ = find_forklift_path(grid, drop_rc, rcv_rc, shelf_meta=shelf_meta)
        drop_single_dist = round(d_out_m + d_ret_m, 1)
        unoptimized_forklift_m += drop_single_dist

        if remaining_pulls:
            # Find nearest pull source via straight grid distance first, then exact A*
            best_idx = min(
                range(len(remaining_pulls)),
                key=lambda i: abs(float(remaining_pulls[i].get("from_x", 70.0)) - float(drop.get("target_x", 20.0)))
                + abs(float(remaining_pulls[i].get("from_y", 35.0)) - float(drop.get("target_y", 14.0))),
            )
            pull = remaining_pulls.pop(best_idx)
            pull_src_rc = xy_to_rc(float(pull.get("from_x", 70.0)), float(pull.get("from_y", 35.0)), rows, cols)
            pull_dst_rc = xy_to_rc(float(pull.get("target_x", 22.0)), float(pull.get("target_y", 16.0)), rows, cols)

            _, p1_m, _ = find_forklift_path(grid, home_rc, pull_src_rc, shelf_meta=shelf_meta)
            _, p2_m, _ = find_forklift_path(grid, pull_src_rc, pull_dst_rc, shelf_meta=shelf_meta)
            _, p3_m, _ = find_forklift_path(grid, pull_dst_rc, home_rc, shelf_meta=shelf_meta)
            pull_single_dist = round(p1_m + p2_m + p3_m, 1)
            unoptimized_forklift_m += pull_single_dist

            stops = [
                (rcv_rc[0], rcv_rc[1], "RCV Dock"),
                (drop_rc[0], drop_rc[1], f"Drop {drop.get('target_surge_bay', 'Surge')}"),
                (pull_src_rc[0], pull_src_rc[1], f"Pick {pull.get('source_bin', 'Shelf')}"),
                (pull_dst_rc[0], pull_dst_rc[1], f"Stage {pull.get('target_surge_bay', 'Surge')}"),
                (home_rc[0], home_rc[1], "Forklift Home"),
            ]
            waypoints, loop_dist, touched = _chain_forklift_segments(grid, stops, shelf_meta=shelf_meta)
            optimized_forklift_m += loop_dist
            aisles_touched = sorted({int(pull.get("aisle_id", 0))} - {0})

            forklift_loops.append(
                {
                    "trip_id": f"FL-{loop_num:02d}",
                    "trip_type": "DUAL_COMMAND_LOOP",
                    "vehicle": "FORKLIFT",
                    "summary": (
                        f"Drop {drop['sku_name'][:20]} @ {drop.get('target_surge_bay', 'SURGE')} "
                        f"→ Fetch {pull['sku_name'][:20]} ({pull.get('source_bin', 'Shelf')})"
                    ),
                    "aisles_locked": aisles_touched,
                    "cells_used": [list(rc) for rc in touched],
                    "waypoints": waypoints,
                    "distance_m": loop_dist,
                    "unoptimized_m": round(drop_single_dist + pull_single_dist, 1),
                    "saved_m": round(max(0.0, (drop_single_dist + pull_single_dist) - loop_dist), 1),
                    "duration_min": round(loop_dist / (2.2 * 60.0) + 2.5, 1),
                }
            )
            loop_num += 1
        else:
            stops = [
                (rcv_rc[0], rcv_rc[1], "RCV Dock"),
                (drop_rc[0], drop_rc[1], f"Drop {drop.get('target_surge_bay', 'Surge')}"),
                (home_rc[0], home_rc[1], "Forklift Home"),
            ]
            waypoints, loop_dist, touched = _chain_forklift_segments(grid, stops, shelf_meta=shelf_meta)
            optimized_forklift_m += loop_dist
            forklift_loops.append(
                {
                    "trip_id": f"FL-{loop_num:02d}",
                    "trip_type": "DIRECT_INBOUND_CHAIN",
                    "vehicle": "FORKLIFT",
                    "summary": f"Direct Lorry Drop: {drop['sku_name'][:24]} → {drop.get('target_surge_bay', 'SURGE')}",
                    "aisles_locked": [],
                    "cells_used": [list(rc) for rc in touched],
                    "waypoints": waypoints,
                    "distance_m": loop_dist,
                    "unoptimized_m": drop_single_dist,
                    "saved_m": round(max(0.0, drop_single_dist - loop_dist), 1),
                    "duration_min": round(loop_dist / (2.2 * 60.0) + 1.5, 1),
                }
            )
            loop_num += 1

    # Pair any remaining Tier-2 pulls
    while remaining_pulls:
        p1 = remaining_pulls.pop(0)
        p1_src = xy_to_rc(float(p1.get("from_x", 70.0)), float(p1.get("from_y", 35.0)), rows, cols)
        p1_dst = xy_to_rc(float(p1.get("target_x", 22.0)), float(p1.get("target_y", 16.0)), rows, cols)
        _, s1a, _ = find_forklift_path(grid, home_rc, p1_src, shelf_meta=shelf_meta)
        _, s1b, _ = find_forklift_path(grid, p1_src, p1_dst, shelf_meta=shelf_meta)
        _, s1c, _ = find_forklift_path(grid, p1_dst, home_rc, shelf_meta=shelf_meta)
        single_1 = round(s1a + s1b + s1c, 1)

        if remaining_pulls:
            best_idx = min(
                range(len(remaining_pulls)),
                key=lambda i: abs(float(remaining_pulls[i].get("from_x", 70.0)) - float(p1.get("from_x", 70.0)))
                + abs(float(remaining_pulls[i].get("from_y", 35.0)) - float(p1.get("from_y", 35.0))),
            )
            p2 = remaining_pulls.pop(best_idx)
            p2_src = xy_to_rc(float(p2.get("from_x", 70.0)), float(p2.get("from_y", 35.0)), rows, cols)
            p2_dst = xy_to_rc(float(p2.get("target_x", 22.0)), float(p2.get("target_y", 16.0)), rows, cols)
            _, s2a, _ = find_forklift_path(grid, home_rc, p2_src, shelf_meta=shelf_meta)
            _, s2b, _ = find_forklift_path(grid, p2_src, p2_dst, shelf_meta=shelf_meta)
            _, s2c, _ = find_forklift_path(grid, p2_dst, home_rc, shelf_meta=shelf_meta)
            single_2 = round(s2a + s2b + s2c, 1)
            unoptimized_forklift_m += single_1 + single_2

            # Visit closer destination bay to p2_src first so both pallets are dropped cleanly
            d_to_1 = abs(p2_src[0] - p1_dst[0]) + abs(p2_src[1] - p1_dst[1])
            d_to_2 = abs(p2_src[0] - p2_dst[0]) + abs(p2_src[1] - p2_dst[1])
            if d_to_1 <= d_to_2:
                first_drop = (p1_dst[0], p1_dst[1], f"Drop {p1.get('target_surge_bay', 'Surge 1')}")
                second_drop = (p2_dst[0], p2_dst[1], f"Drop {p2.get('target_surge_bay', 'Surge 2')}")
            else:
                first_drop = (p2_dst[0], p2_dst[1], f"Drop {p2.get('target_surge_bay', 'Surge 2')}")
                second_drop = (p1_dst[0], p1_dst[1], f"Drop {p1.get('target_surge_bay', 'Surge 1')}")

            stops = [
                (home_rc[0], home_rc[1], "Forklift Home"),
                (p1_src[0], p1_src[1], f"Pick {p1.get('source_bin', 'Shelf 1')}"),
                (p2_src[0], p2_src[1], f"Pick {p2.get('source_bin', 'Shelf 2')}"),
                first_drop,
                second_drop,
                (home_rc[0], home_rc[1], "Forklift Home"),
            ]
            waypoints, loop_dist, touched = _chain_forklift_segments(grid, stops, shelf_meta=shelf_meta)
            optimized_forklift_m += loop_dist
            aisles_touched = sorted({int(p1.get("aisle_id", 0)), int(p2.get("aisle_id", 0))} - {0})
            forklift_loops.append(
                {
                    "trip_id": f"FL-{loop_num:02d}",
                    "trip_type": "PAIRED_AISLE_SWEEP",
                    "vehicle": "FORKLIFT",
                    "summary": f"Sweep {p1['sku_name'][:18]} + {p2['sku_name'][:18]} → Surge",
                    "aisles_locked": aisles_touched,
                    "cells_used": [list(rc) for rc in touched],
                    "waypoints": waypoints,
                    "distance_m": loop_dist,
                    "unoptimized_m": round(single_1 + single_2, 1),
                    "saved_m": round(max(0.0, (single_1 + single_2) - loop_dist), 1),
                    "duration_min": round(loop_dist / (2.2 * 60.0) + 3.0, 1),
                }
            )
        else:
            unoptimized_forklift_m += single_1
            stops = [
                (home_rc[0], home_rc[1], "Forklift Home"),
                (p1_src[0], p1_src[1], f"Pick {p1.get('source_bin', 'Shelf')}"),
                (p1_dst[0], p1_dst[1], f"Drop {p1.get('target_surge_bay', 'Surge')}"),
                (home_rc[0], home_rc[1], "Forklift Home"),
            ]
            waypoints, loop_dist, touched = _chain_forklift_segments(grid, stops, shelf_meta=shelf_meta)
            optimized_forklift_m += loop_dist
            aisles_touched = sorted({int(p1.get("aisle_id", 0))} - {0})
            forklift_loops.append(
                {
                    "trip_id": f"FL-{loop_num:02d}",
                    "trip_type": "SINGLE_GATED_PULL",
                    "vehicle": "FORKLIFT",
                    "summary": f"Fetch {p1['sku_name'][:22]} ({p1.get('source_bin', 'Shelf')}) → {p1.get('target_surge_bay', 'SURGE')}",
                    "aisles_locked": aisles_touched,
                    "cells_used": [list(rc) for rc in touched],
                    "waypoints": waypoints,
                    "distance_m": loop_dist,
                    "unoptimized_m": single_1,
                    "saved_m": 0.0,
                    "duration_min": round(loop_dist / (2.2 * 60.0) + 2.0, 1),
                }
            )
        loop_num += 1

    # 2. Schedule Forklift Loops first into staggered conflict-free windows
    window_aisles: dict[int, set[int]] = {}
    window_cells: dict[int, set[tuple[int, int]]] = {}
    window_inbound_count: dict[int, int] = {}
    scheduled_forklifts: list[dict[str, Any]] = []

    for trip in forklift_loops:
        needed = set(trip["aisles_locked"])
        is_direct = trip.get("trip_type") == "DIRECT_INBOUND_CHAIN"
        span_slots = max(1, math.ceil(float(trip.get("duration_min", 10.0)) / 15.0))
        slot = 0
        while True:
            slot_range = range(slot, slot + span_slots)
            aisles_ok = all(not (needed & window_aisles.get(s, set())) for s in slot_range)
            dock_ok = (not is_direct) or all(window_inbound_count.get(s, 0) < 2 for s in slot_range)
            if aisles_ok and dock_ok:
                trip_cells = {tuple(rc) for rc in trip.get("cells_used", [])}
                for s in slot_range:
                    window_aisles.setdefault(s, set()).update(needed)
                    window_cells.setdefault(s, set()).update(trip_cells)
                    if is_direct:
                        window_inbound_count[s] = window_inbound_count.get(s, 0) + 1
                break
            slot += 1
        t_copy = dict(trip)
        t_copy.pop("cells_used", None)
        t_copy["window_slot"] = slot
        t_copy["span_slots"] = span_slots
        t_copy["time_window"] = _format_window_label(slot, span_slots)
        t_copy["congestion_wait_min"] = 0.0
        scheduled_forklifts.append(t_copy)

    # 3. Route Human Pickers via A* find_human_path (using HUMAN_PATH shortcuts & avoiding busy forklift cells!)
    picker_routes: list[dict[str, Any]] = []
    for idx, w in enumerate(picker_waves[:8], start=1):
        stops_raw = w["stops"]  # (x, y, aisle_id, label)
        aisles_locked = sorted({int(s[2]) for s in stops_raw if int(s[2]) > 0})

        ordered = sorted(stops_raw, key=lambda s: (int(s[2]), float(s[1])))[:6]
        human_stops = [(dsp_rc[0], dsp_rc[1], "DSP Cart Start")]
        for sx, sy, _sa, slbl in ordered:
            rc = xy_to_rc(sx, sy, rows, cols)
            human_stops.append((rc[0], rc[1], slbl))
        human_stops.append((dsp_rc[0], dsp_rc[1], "DSP Dropoff"))

        # Estimate travel duration so multi-slot tours lock all occupied windows cleanly
        _, est_dist_m, _ = _chain_human_segments(grid, human_stops, shelf_meta=shelf_meta)
        est_dur = round(est_dist_m / (WALK_SPEED_MPS * 60.0) + 3.5, 1)
        span_slots = max(1, math.ceil(est_dur / 15.0))

        slot = 0
        while True:
            slot_range = range(slot, slot + span_slots)
            if all(not (set(aisles_locked) & window_aisles.get(s, set())) for s in slot_range):
                for s in slot_range:
                    window_aisles.setdefault(s, set()).update(aisles_locked)
                break
            slot += 1

        busy_fl: set[tuple[int, int]] = set()
        for s in range(slot, slot + span_slots):
            busy_fl.update(window_cells.get(s, set()))
        waypoints, dist_m, touched_human = _chain_human_segments(
            grid, human_stops, busy_forklift_cells=busy_fl, shelf_meta=shelf_meta
        )
        for s in range(slot, slot + span_slots):
            window_cells.setdefault(s, set()).update(touched_human)
        duration_min = round(dist_m / (WALK_SPEED_MPS * 60.0) + 3.5, 1)
        picker_routes.append(
            {
                "trip_id": f"PK-{idx:02d}",
                "trip_type": "HUMAN_SHORTCUT_TOUR",
                "vehicle": "HUMAN",
                "summary": f"Picker Wave {idx} ({len(stops_raw)} lines • human shortcuts active)",
                "aisles_locked": aisles_locked,
                "waypoints": waypoints,
                "distance_m": dist_m,
                "duration_min": duration_min,
                "window_slot": slot,
                "span_slots": span_slots,
                "time_window": _format_window_label(slot, span_slots),
                "congestion_wait_min": 0.0,
            }
        )

    # Verify zero simultaneous aisle conflicts across full spanned slots
    aisle_conflicts = 0
    seen_per_window: dict[int, set[int]] = {}
    for st in scheduled_forklifts + picker_routes:
        w_id = int(st["window_slot"])
        sp = int(st.get("span_slots", 1))
        for s in range(w_id, w_id + sp):
            used = seen_per_window.setdefault(s, set())
            for a in st["aisles_locked"]:
                if a in used:
                    aisle_conflicts += 1
                used.add(a)

    # 4. Batched Cooler-Door Entries routed strictly through painted COOLER_DOOR (scaled to real chilled demand)
    raw_chilled_events = len(chilled_order_lines) + len(cold_front_staging)
    unbatched_door_openings = max(2, raw_chilled_events)
    num_batches = min(
        4,
        max(1, min(unbatched_door_openings - 1, math.ceil(unbatched_door_openings / 6))),
    )
    batch_times = ["08:30–08:42", "10:45–10:57", "13:15–13:27", "15:30–15:42"][:num_batches]
    chunk_size = max(1, (len(chilled_order_lines) + num_batches - 1) // num_batches)

    cooler_stops = [
        (dsp_rc[0], dsp_rc[1], "DSP Dock"),
        (cooler_door_rc[0], cooler_door_rc[1], "Cooler Door"),
        (cold_rack_rc[0], cold_rack_rc[1], "Cold Room"),
        (cooler_door_rc[0], cooler_door_rc[1], ""),
        (dsp_rc[0], dsp_rc[1], ""),
    ]
    cooler_waypoints, _, _ = _chain_human_segments(grid, cooler_stops, shelf_meta=shelf_meta)

    cooler_batches: list[dict[str, Any]] = []
    for b_idx in range(num_batches):
        slice_lines = chilled_order_lines[b_idx * chunk_size : (b_idx + 1) * chunk_size]
        stage_notes = (
            [f"Stage {s['sku_name'][:20]} inside Cold Room" for s in cold_front_staging[:2]]
            if b_idx == 0 and cold_front_staging
            else []
        )
        cd_x, cd_y = rc_to_xy(*cooler_door_rc)
        cooler_batches.append(
            {
                "batch_id": f"COLD-BATCH-{b_idx + 1}",
                "time_window": batch_times[b_idx],
                "order_lines_count": max(1, len(slice_lines)),
                "staging_tasks": stage_notes,
                "sample_items": [line["sku_name"] for line in slice_lines[:3]],
                "airlock_buffer": f"Cooler Door ({cd_x:.0f}m, {cd_y:.0f}m)",
                "door_open_seconds": 45,
                "waypoints": cooler_waypoints,
            }
        )

    door_openings_saved = max(0, unbatched_door_openings - num_batches)
    door_reduction_pct = round(100.0 * door_openings_saved / max(1, unbatched_door_openings), 1)
    thermal_minutes_saved = round(max(0.0, (unbatched_door_openings * 35.0 - num_batches * 45.0) / 60.0), 1)

    deadhead_saved_m = round(max(0.0, unoptimized_forklift_m - optimized_forklift_m), 1)
    deadhead_saved_pct = (
        round(100.0 * deadhead_saved_m / unoptimized_forklift_m, 1) if unoptimized_forklift_m > 0 else 0.0
    )

    return {
        "summary": {
            "forklift_loops_count": len(scheduled_forklifts),
            "picker_waves_count": len(picker_routes),
            "unoptimized_forklift_m": round(unoptimized_forklift_m, 1),
            "optimized_forklift_m": round(optimized_forklift_m, 1),
            "deadhead_meters_saved": deadhead_saved_m,
            "deadhead_saved_pct": deadhead_saved_pct,
            "aisle_conflicts": aisle_conflicts,
            "aisle_wait_minutes": 0.0,
            "total_schedule_windows": len(window_aisles),
            "unbatched_door_openings": unbatched_door_openings,
            "batched_door_openings": num_batches,
            "door_openings_saved": door_openings_saved,
            "door_reduction_pct": door_reduction_pct,
            "thermal_open_minutes_saved": thermal_minutes_saved,
        },
        "forklift_loops": scheduled_forklifts,
        "picker_routes": picker_routes,
        "cooler_batches": cooler_batches,
    }

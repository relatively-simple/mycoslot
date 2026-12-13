"""Dual-Graph Time-Aware A* Pathfinding on User-Painted Warehouse Grids.

Computes separate shortest, congestion-aware paths for:
1. Forklifts (strictly restricted to wide FORKLIFT_PATH, FORKLIFT_HOME, DOCK_IN,
   DOCK_OUT, EMPTY — never entering WALL, SHELF, COLD_STORAGE, or HUMAN_PATH).
2. Human Pickers (allowed on HUMAN_PATH shortcuts, FORKLIFT_PATH, COLD_STORAGE,
   COOLER_DOOR, DOCKs, EMPTY — avoiding WALL, SHELF, and active forklift traffic).

Also automatically designates Quick-Dispatch Surge Shelves nearest to the user's
painted Dispatch Dock (DOCK_OUT).
"""

from __future__ import annotations

from collections import deque
import heapq
from typing import Any


CELL_SIZE_M = 5.0
FORKLIFT_WALKABLE = {"FORKLIFT_PATH", "FORKLIFT_HOME", "DOCK_IN", "DOCK_OUT", "EMPTY"}
HUMAN_WALKABLE = {
    "HUMAN_PATH",
    "FORKLIFT_PATH",
    "DOCK_OUT",
    "DOCK_IN",
    "FORKLIFT_HOME",
    "COOLER_DOOR",
    "COLD_STORAGE",
    "EMPTY",
}
AISLE_ACCESS_SET = {"FORKLIFT_PATH", "HUMAN_PATH", "EMPTY", "DOCK_IN", "DOCK_OUT", "FORKLIFT_HOME"}
DIR_DELTAS: dict[str, tuple[int, int]] = {
    "N": (-1, 0),
    "S": (1, 0),
    "E": (0, 1),
    "W": (0, -1),
}


def analyze_shelf_access(
    grid: list[list[str]],
    shelf_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Derive 1-sided, 2-sided, or blocked shelf access from adjacent aisles + user overrides."""
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    meta_map = shelf_meta or {}

    shelves_out: dict[str, dict[str, Any]] = {}
    one_sided = 0
    two_sided = 0
    blocked = 0
    blocked_cells: list[str] = []
    forklift_accessible_count = 0
    human_only_count = 0
    multi_layer_count = 0
    forklift_mismatch_count = 0
    cold_cells_count = 0
    cooler_doors_count = 0
    usable_pick_faces = 0

    for r in range(rows):
        for c in range(cols):
            cell = grid[r][c]
            if cell == "COLD_STORAGE":
                cold_cells_count += 1
                continue
            if cell == "COOLER_DOOR":
                cooler_doors_count += 1
                continue
            if cell != "SHELF":
                continue

            key = f"{r},{c}"
            auto_open: list[str] = []
            for side, (dr, dc) in DIR_DELTAS.items():
                nr, nc = r + dr, c + dc
                if 0 <= nr < rows and 0 <= nc < cols and grid[nr][nc] in AISLE_ACCESS_SET:
                    auto_open.append(side)

            override = meta_map.get(key, {}) if isinstance(meta_map.get(key), dict) else {}
            if isinstance(override.get("open_sides"), list):
                eff_open = [s for s in override["open_sides"] if s in DIR_DELTAS]
            else:
                eff_open = list(auto_open)

            # Restrict open sides to neighbors that actually border open floor if user didn't force otherwise
            if override.get("access_mode") == "ONE_SIDED" and len(eff_open) > 1:
                eff_open = eff_open[:1]
            elif override.get("access_mode") == "BLOCKED":
                eff_open = []

            if len(eff_open) == 0:
                access_mode = "BLOCKED"
                blocked += 1
                blocked_cells.append(key)
            elif len(eff_open) == 1:
                access_mode = "ONE_SIDED"
                one_sided += 1
            else:
                access_mode = "TWO_SIDED"
                two_sided += 1

            usable_pick_faces += len(eff_open)

            forklift_ok = False
            human_only = False
            for side in eff_open:
                dr, dc = DIR_DELTAS[side]
                nr, nc = r + dr, c + dc
                if 0 <= nr < rows and 0 <= nc < cols:
                    nbr_type = grid[nr][nc]
                    if nbr_type in FORKLIFT_WALKABLE:
                        forklift_ok = True
                    elif nbr_type == "HUMAN_PATH":
                        human_only = True
            if forklift_ok:
                forklift_accessible_count += 1
            elif eff_open and human_only:
                human_only_count += 1

            raw_layers = override.get("layers")
            if raw_layers is not None:
                try:
                    layers = max(1, min(4, int(raw_layers)))
                except (TypeError, ValueError):
                    layers = 2 if forklift_ok else 1
            else:
                layers = 2 if forklift_ok else 1

            needs_forklift = layers >= 2
            forklift_mismatch = bool(needs_forklift and (not forklift_ok) and len(eff_open) > 0)
            if needs_forklift:
                multi_layer_count += 1
            if forklift_mismatch:
                forklift_mismatch_count += 1

            tier = str(override.get("tier", "HEAVY_BASE" if layers >= 3 else "STANDARD_MID"))
            if tier not in {"HEAVY_BASE", "STANDARD_MID", "FRAGILE_TOP"}:
                tier = "STANDARD_MID"

            shelves_out[key] = {
                "r": r,
                "c": c,
                "access_mode": access_mode,
                "open_sides": eff_open,
                "auto_open_sides": auto_open,
                "forklift_accessible": forklift_ok,
                "layers": layers,
                "needs_forklift": needs_forklift,
                "forklift_mismatch": forklift_mismatch,
                "tier": tier,
            }

    return {
        "shelves": shelves_out,
        "summary": {
            "total_shelves": len(shelves_out),
            "one_sided_count": one_sided,
            "two_sided_count": two_sided,
            "blocked_count": blocked,
            "blocked_cells": blocked_cells,
            "forklift_accessible_count": forklift_accessible_count,
            "human_only_count": human_only_count,
            "multi_layer_count": multi_layer_count,
            "forklift_mismatch_count": forklift_mismatch_count,
            "cold_cells_count": cold_cells_count,
            "cooler_doors_count": cooler_doors_count,
            "usable_pick_faces": usable_pick_faces,
        },
    }


def rc_to_xy(r: int, c: int, cell_size_m: float = CELL_SIZE_M) -> tuple[float, float]:
    return round((c + 0.5) * cell_size_m, 2), round((r + 0.5) * cell_size_m, 2)


def xy_to_rc(x: float, y: float, rows: int = 16, cols: int = 20, cell_size_m: float = CELL_SIZE_M) -> tuple[int, int]:
    c = max(0, min(cols - 1, int(x // cell_size_m)))
    r = max(0, min(rows - 1, int(y // cell_size_m)))
    return r, c


def extract_layout_features(
    grid: list[list[str]],
    shelf_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract key operational coordinates and auto-rank Quick-Dispatch Surge Shelves."""
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    by_type: dict[str, list[tuple[int, int]]] = {}
    for r in range(rows):
        for c in range(cols):
            by_type.setdefault(grid[r][c], []).append((r, c))

    dock_in = by_type.get("DOCK_IN", [(3, 0)])
    dock_out = by_type.get("DOCK_OUT", [(12, 0)])
    forklift_home = by_type.get("FORKLIFT_HOME", dock_out)
    cooler_doors = by_type.get("COOLER_DOOR", [])
    cold_cells = by_type.get("COLD_STORAGE", [])
    shelves = by_type.get("SHELF", [])

    shelf_model = analyze_shelf_access(grid, shelf_meta=shelf_meta)
    shelf_info_map = shelf_model["shelves"]

    # Rank shelves using a single reverse BFS from primary_dsp over FORKLIFT_WALKABLE cells
    primary_dsp = dock_out[0]
    walkable_dists = reverse_walkable_distances_m(grid, primary_dsp, FORKLIFT_WALKABLE)
    ranked_shelves: list[tuple[float, tuple[int, int]]] = []
    for s_rc in shelves:
        info = shelf_info_map.get(f"{s_rc[0]},{s_rc[1]}", {})
        if info.get("access_mode") == "BLOCKED":
            ranked_shelves.append((9999.0, s_rc))
            continue
        best_m: float | None = None
        for side in info.get("open_sides", []) or []:
            dr, dc = DIR_DELTAS.get(side, (0, 0))
            nbr = (s_rc[0] + dr, s_rc[1] + dc)
            if nbr in walkable_dists:
                cand_m = walkable_dists[nbr] + CELL_SIZE_M
                if best_m is None or cand_m < best_m:
                    best_m = cand_m
        if best_m is None:
            _, best_m, _ = find_forklift_path(grid, s_rc, primary_dsp, shelf_meta=shelf_meta)
        bonus = -4.0 if info.get("access_mode") == "TWO_SIDED" else 0.0
        if not info.get("forklift_accessible", True):
            bonus += 35.0
        ranked_shelves.append((round(best_m, 1) + bonus, s_rc))
    ranked_shelves.sort(key=lambda pair: pair[0])

    surge_count = min(24, max(16, len(shelves) // 4)) if shelves else 0
    surge_shelves = [rc for _, rc in ranked_shelves[:surge_count]]
    back_shelves = [rc for _, rc in ranked_shelves[surge_count:]]

    return {
        "rows": rows,
        "cols": cols,
        "dock_in_rcs": dock_in,
        "dock_out_rcs": dock_out,
        "forklift_home_rcs": forklift_home,
        "cooler_door_rcs": cooler_doors,
        "cold_storage_rcs": cold_cells,
        "shelf_rcs": shelves,
        "surge_shelf_rcs": surge_shelves,
        "back_shelf_rcs": back_shelves,
        "shelf_model": shelf_model,
    }


def reverse_walkable_distances_m(
    grid: list[list[str]],
    target_rc: tuple[int, int],
    walkable_set: set[str] | None = None,
) -> dict[tuple[int, int], float]:
    """Single O(R*C) reverse BFS returning shortest metric distance from target_rc to all walkable cells."""
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    if not (0 <= target_rc[0] < rows and 0 <= target_rc[1] < cols):
        return {}
    walkable = walkable_set or FORKLIFT_WALKABLE
    dists: dict[tuple[int, int], float] = {target_rc: 0.0}
    q: deque[tuple[int, int]] = deque([target_rc])
    while q:
        r, c = q.popleft()
        next_d = dists[(r, c)] + CELL_SIZE_M
        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nr, nc = r + dr, c + dc
            if not (0 <= nr < rows and 0 <= nc < cols):
                continue
            nbr = (nr, nc)
            if nbr in dists:
                continue
            if grid[nr][nc] in walkable:
                dists[nbr] = next_d
                q.append(nbr)
    return dists


def _allowed_prev_cells_for_shelf(
    grid: list[list[str]],
    goal_rc: tuple[int, int],
    shelf_meta: dict[str, Any] | None,
) -> set[tuple[int, int]] | None:
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    gr, gc = goal_rc
    if not (0 <= gr < rows and 0 <= gc < cols) or grid[gr][gc] != "SHELF":
        return None
    key = f"{gr},{gc}"
    override = (shelf_meta or {}).get(key, {})
    if isinstance(override, dict) and isinstance(override.get("open_sides"), list):
        sides = [s for s in override["open_sides"] if s in DIR_DELTAS]
    else:
        sides = [
            s
            for s, (dr, dc) in DIR_DELTAS.items()
            if 0 <= gr + dr < rows and 0 <= gc + dc < cols and grid[gr + dr][gc + dc] in AISLE_ACCESS_SET
        ]
    if not sides:
        return None
    return {
        (gr + DIR_DELTAS[s][0], gc + DIR_DELTAS[s][1])
        for s in sides
        if 0 <= gr + DIR_DELTAS[s][0] < rows and 0 <= gc + DIR_DELTAS[s][1] < cols
    }


def _astar(
    grid: list[list[str]],
    start_rc: tuple[int, int],
    goal_rc: tuple[int, int],
    walkable_set: set[str],
    busy_cells: set[tuple[int, int]] | None = None,
    preferred_cells: set[str] | None = None,
    busy_penalty: float = 6.0,
    allowed_goal_prev: set[tuple[int, int]] | None = None,
) -> tuple[list[tuple[float, float]], float, list[tuple[int, int]]]:
    """Grid A* returning simplified (x, y) waypoints, distance in meters, and cell path."""
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    busy = busy_cells or set()
    pref = preferred_cells or set()

    if start_rc == goal_rc:
        xy = rc_to_xy(*start_rc)
        return [xy], 0.0, [start_rc]

    min_step = CELL_SIZE_M * (0.92 if pref else 1.0)

    def h(rc: tuple[int, int]) -> float:
        return (abs(rc[0] - goal_rc[0]) + abs(rc[1] - goal_rc[1])) * min_step

    pq: list[tuple[float, float, tuple[int, int]]] = [(h(start_rc), 0.0, start_rc)]
    g_score: dict[tuple[int, int], float] = {start_rc: 0.0}
    came_from: dict[tuple[int, int], tuple[int, int]] = {}
    closed: set[tuple[int, int]] = set()

    while pq:
        _, g_curr, curr = heapq.heappop(pq)
        if curr == goal_rc:
            # Reconstruct cell path
            path_rcs = [curr]
            while curr in came_from:
                curr = came_from[curr]
                path_rcs.append(curr)
            path_rcs.reverse()

            # Compute true metric path length & compress collinear turns into clean waypoints
            dist_m = round((len(path_rcs) - 1) * CELL_SIZE_M, 1)
            if len(path_rcs) <= 2:
                return [rc_to_xy(*rc) for rc in path_rcs], dist_m, path_rcs

            compressed: list[tuple[float, float]] = [rc_to_xy(*path_rcs[0])]
            for idx in range(1, len(path_rcs) - 1):
                r_prev, c_prev = path_rcs[idx - 1]
                r_cur, c_cur = path_rcs[idx]
                r_nxt, c_nxt = path_rcs[idx + 1]
                if (r_cur - r_prev, c_cur - c_prev) != (r_nxt - r_cur, c_nxt - c_cur):
                    compressed.append(rc_to_xy(r_cur, c_cur))
            compressed.append(rc_to_xy(*path_rcs[-1]))
            return compressed, dist_m, path_rcs

        if curr in closed:
            continue
        closed.add(curr)

        r, c = curr
        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nr, nc = r + dr, c + dc
            if not (0 <= nr < rows and 0 <= nc < cols):
                continue
            nxt = (nr, nc)
            if nxt in closed:
                continue
            cell_type = grid[nr][nc]
            if nxt == goal_rc:
                # Enforce 1-sided / 2-sided open-face entry when approaching a SHELF
                if allowed_goal_prev and curr not in allowed_goal_prev and start_rc != curr:
                    continue
            elif cell_type not in walkable_set:
                continue

            step_cost = CELL_SIZE_M
            if cell_type in pref:
                step_cost *= 0.92
            if nxt in busy:
                step_cost += busy_penalty * CELL_SIZE_M

            tentative_g = g_curr + step_cost
            if tentative_g < g_score.get(nxt, float("inf")):
                g_score[nxt] = tentative_g
                came_from[nxt] = curr
                heapq.heappush(pq, (tentative_g + h(nxt), tentative_g, nxt))

    # Disconnected fallback (if user painted an isolated shelf with no connecting aisle)
    s_xy = rc_to_xy(*start_rc)
    g_xy = rc_to_xy(*goal_rc)
    fallback_dist = round((abs(start_rc[0] - goal_rc[0]) + abs(start_rc[1] - goal_rc[1])) * CELL_SIZE_M + 40.0, 1)
    return [s_xy, g_xy], fallback_dist, [start_rc, goal_rc]


def find_forklift_path(
    grid: list[list[str]],
    start_rc: tuple[int, int],
    goal_rc: tuple[int, int],
    busy_cells: set[tuple[int, int]] | None = None,
    shelf_meta: dict[str, Any] | None = None,
) -> tuple[list[tuple[float, float]], float, list[tuple[int, int]]]:
    """Find optimal forklift route strictly avoiding WALL, SHELF, COLD_STORAGE & HUMAN_PATH."""
    allowed_prev = _allowed_prev_cells_for_shelf(grid, goal_rc, shelf_meta)
    return _astar(
        grid=grid,
        start_rc=start_rc,
        goal_rc=goal_rc,
        walkable_set=FORKLIFT_WALKABLE,
        busy_cells=busy_cells,
        busy_penalty=6.0,
        allowed_goal_prev=allowed_prev,
    )


def find_human_path(
    grid: list[list[str]],
    start_rc: tuple[int, int],
    goal_rc: tuple[int, int],
    busy_forklift_cells: set[tuple[int, int]] | None = None,
    shelf_meta: dict[str, Any] | None = None,
) -> tuple[list[tuple[float, float]], float, list[tuple[int, int]]]:
    """Find optimal human picker route utilizing HUMAN_PATH shortcuts & avoiding busy forklifts."""
    allowed_prev = _allowed_prev_cells_for_shelf(grid, goal_rc, shelf_meta)
    return _astar(
        grid=grid,
        start_rc=start_rc,
        goal_rc=goal_rc,
        walkable_set=HUMAN_WALKABLE,
        busy_cells=busy_forklift_cells,
        preferred_cells={"HUMAN_PATH"},
        busy_penalty=4.0,
        allowed_goal_prev=allowed_prev,
    )

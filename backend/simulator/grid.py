"""8,000 m2 (100 m x 80 m) Warehouse Floorplan Geometry & Surge Bay Tracker.

Matches Figure 1 of the MycoSlot specification while strictly isolating
Cold/Perishable stock from ambient Elastic Surge space:
- Width = 100.0 m (X), Depth = 80.0 m (Y) -> 8,000 m2
- RCV (Receiving Dock): (4.0, 66.0)
- DSP (Dispatch Dock): (4.0, 18.0)
- COLD_PERISHABLE (15% SKUs): X in [12, 34], Y in [46, 76] (Cold Front staging @ Y=48..54)
- STATIC_FAST_A (20% SKUs): X in [12, 34], Y in [26, 42]
- ELASTIC_SURGE (480 m2 = 6% floor beside DSP): X in [12, 36], Y in [6, 24] -> 60 pallet bays
- STATIC_BC_CORE (65% Med/Slow SKUs): X in [40, 96], Y in [8, 74] across 8 parallel aisles
"""

from __future__ import annotations

from dataclasses import dataclass, field


WAREHOUSE_WIDTH_M = 100.0
WAREHOUSE_DEPTH_M = 80.0
RCV_COORDS = (4.0, 66.0)
DSP_COORDS = (4.0, 18.0)
CROSS_AISLE_YS = (6.0, 40.0, 76.0)
SURGE_ZONE_CAPACITY_BAYS = 60  # 480 m2 / 8 m2 gross pallet footprint per bay


@dataclass
class SurgeBaySlot:
    """Represents one physical bay inside the 480 m2 (6%) Elastic Surge Zone."""

    bay_id: str
    x: float
    y: float
    sku_id: str | None = None
    sku_name: str | None = None
    family: str | None = None
    ttl_shifts_left: int = 0
    remaining_cases: int = 0
    placed_shift: int = 0
    qr_verified: bool = True
    stalled: bool = False


def build_surge_bays() -> list[SurgeBaySlot]:
    """Create the 60 bays inside the 480 m2 Elastic Surge Zone (X=12..36, Y=6..24)."""
    bays: list[SurgeBaySlot] = []
    # 12 columns x 5 rows = 60 bays directly beside Dispatch
    idx = 1
    for col in range(12):
        x = 13.0 + col * 1.9
        for row in range(5):
            y = 7.5 + row * 3.5
            bays.append(
                SurgeBaySlot(
                    bay_id=f"SURGE-{idx:02d}",
                    x=round(x, 2),
                    y=round(y, 2),
                )
            )
            idx += 1
    return bays


@dataclass
class FloorZonesSummary:
    """Static metadata describing warehouse floor zones for UI floorplan rendering."""

    width_m: float = WAREHOUSE_WIDTH_M
    depth_m: float = WAREHOUSE_DEPTH_M
    rcv: tuple[float, float] = RCV_COORDS
    dsp: tuple[float, float] = DSP_COORDS
    cross_aisles_y: tuple[float, float, float] = CROSS_AISLE_YS
    zones: list[dict] = field(
        default_factory=lambda: [
            {
                "id": "COLD_PERISHABLE",
                "label": "Cold / Perishable Room (15% SKUs • FEFO)",
                "x": 12,
                "y": 46,
                "w": 24,
                "h": 30,
                "color": "#0284c7",
            },
            {
                "id": "STATIC_FAST_A",
                "label": "Static Fast-Movers (20% SKUs • Fixed)",
                "x": 12,
                "y": 26,
                "w": 24,
                "h": 16,
                "color": "#475569",
            },
            {
                "id": "ELASTIC_SURGE",
                "label": "Elastic Surge Zone (6% • 480 m² • 60 Bays)",
                "x": 12,
                "y": 6,
                "w": 24,
                "h": 18,
                "color": "#15803d",
            },
            {
                "id": "STATIC_BC_CORE",
                "label": "Static Med / Slow Core Racks (65% SKUs • Aisles 1–8)",
                "x": 40,
                "y": 6,
                "w": 56,
                "h": 70,
                "color": "#64748b",
            },
        ]
    )

"""Perishable FEFO Rescue Monitor, Cold-Room Front Staging & Supplier PO Alerts.

Handles bidirectional demand shocks cleanly:
1. Downward Shock (Inverse Perishable Rescue): Flags chilled & ambient expiry-
   sensitive pallets whose projected depletion horizon exceeds 80% of remaining
   shelf-life so operators execute priority FEFO dispatch or B2B markdowns before
   spoilage occurs.
2. Cold-Room Internal Front-of-Cooler Staging: Optimizes surging chilled SKUs
   strictly inside the Cold Room without ever breaching Cold-Chain boundaries.
3. Realistic Upward Supplier PO Alerts: Triggers early replenishment purchase
   orders only when Q85 surge demand over supplier lead time exceeds stock +
   already-ordered inbound pallets.
"""

from __future__ import annotations

from typing import Any


def evaluate_perishables_and_reorders(
    sku_states: list[dict[str, Any]],
    shock_direction: str = "NEUTRAL",
) -> dict[str, Any]:
    """Generate FEFO rescue alerts, Cold-Room front staging, and early PO alerts."""
    fefo_rescue_alerts: list[dict[str, Any]] = []
    cold_front_staging: list[dict[str, Any]] = []
    supplier_po_alerts: list[dict[str, Any]] = []

    for item in sku_states:
        days_left = item.get("days_to_expiry")
        stock = int(item.get("stock_qty", 0))
        daily_demand_q50 = max(0.5, float(item.get("predicted_daily_demand", 1.0)))
        daily_demand_q85 = max(daily_demand_q50, float(item.get("q85_daily_demand", daily_demand_q50 * 1.25)))
        lead_time = int(item.get("lead_time_days", 3))
        on_order = int(item.get("on_order_qty", 0))
        temp_zone = item.get("temp_zone", "AMBIENT")

        # 1. Inverse-shock FEFO expiry watch
        if days_left is not None and stock > 0:
            days_of_supply = stock / daily_demand_q50
            if days_of_supply > 0.80 * max(1, days_left) or days_left <= 6:
                units_at_risk = max(0, int(round(stock - daily_demand_q50 * days_left * 0.90)))
                if units_at_risk > 0:
                    urgency = "CRITICAL" if days_left <= 4 else "HIGH"
                    action = (
                        "Priority FEFO Dispatch + 20% Trade Clearance"
                        if urgency == "CRITICAL"
                        else "Priority FEFO Wave Allocation"
                    )
                    fefo_rescue_alerts.append(
                        {
                            "sku_id": item["sku_id"],
                            "sku_name": item["sku_name"],
                            "family": item["family"],
                            "temp_zone": temp_zone,
                            "bin_id": item["bin_id"],
                            "stock_qty": stock,
                            "days_to_expiry": int(days_left),
                            "days_of_supply_at_current_rate": round(days_of_supply, 1),
                            "units_at_risk": units_at_risk,
                            "urgency": urgency,
                            "recommended_action": action,
                        }
                    )

        # 2. Cold-Room internal front-of-cooler staging (strictly inside Cold Room)
        if temp_zone == "CHILLED" and shock_direction == "UPWARD" and item.get("surge_factor", 1.0) >= 1.25:
            cold_front_staging.append(
                {
                    "sku_id": item["sku_id"],
                    "sku_name": item["sku_name"],
                    "from_bin": item["bin_id"],
                    "to_cold_staging": "COLD-FRONT-AIRLOCK",
                    "note": "Staged inside Cold Room Airlock (Zero ambient breach & shorter cooler entry)",
                }
            )

        # 3. Realistic supplier purchase-order alert (Q85 over lead time > stock + on_order)
        needed_over_lead = daily_demand_q85 * lead_time
        if needed_over_lead > (stock + on_order) and item.get("surge_factor", 1.0) >= 1.5:
            shortfall = int(round(needed_over_lead - (stock + on_order)))
            if shortfall >= 20:
                supplier_po_alerts.append(
                    {
                        "sku_id": item["sku_id"],
                        "sku_name": item["sku_name"],
                        "family": item["family"],
                        "current_stock": stock,
                        "on_order_qty": on_order,
                        "lead_time_days": lead_time,
                        "q85_lead_demand": int(round(needed_over_lead)),
                        "recommended_po_units": shortfall,
                    }
                )

    fefo_rescue_alerts.sort(key=lambda r: (r["days_to_expiry"], -r["units_at_risk"]))
    supplier_po_alerts.sort(key=lambda r: -r["recommended_po_units"])

    return {
        "fefo_rescue_alerts": fefo_rescue_alerts[:15],
        "cold_front_staging": cold_front_staging[:8],
        "supplier_po_alerts": supplier_po_alerts[:8],
    }

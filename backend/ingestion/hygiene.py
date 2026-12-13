"""Legacy CSV Hygiene Gate, Quarantine Engine, and Location-Entropy Drift Model.

Handles messy WMS / spreadsheet exports without rigid ERP connectors:
- Normalizes heterogeneous column names (e.g. SKU_ID / ItemCode / sku, Bin / Slot)
- Audits missing barcode scans, duplicate bin claims, negative stock, missing expiry
- Computes per-SKU scan-noise penalty C_error = lambda_err * eps_hat * pallet_value
- Quarantines noisy SKUs (eps_hat > 0.20) from active Tier-2 pulls
- Computes multi-shift location-entropy / ghost-inventory drift curves
"""

from __future__ import annotations

import io
from typing import Any
import zlib
import numpy as np
import pandas as pd

from backend.ingestion.schemas import HygieneIssue, HygieneReport, ShiftInventoryRow


COLUMN_ALIASES: dict[str, list[str]] = {
    "sku_id": ["sku_id", "sku", "itemcode", "item_code", "product_id", "code"],
    "sku_name": ["sku_name", "name", "description", "item_name", "product_name"],
    "family": ["family", "category", "dept", "product_family"],
    "zone": ["zone", "storage_zone", "area"],
    "temp_zone": ["temp_zone", "temperature", "cold_flag", "storage_temp"],
    "bin_id": ["bin_id", "bin", "slot", "location", "rack_bin"],
    "x": ["x", "x_m", "pos_x", "coord_x"],
    "y": ["y", "y_m", "pos_y", "coord_y"],
    "aisle_id": ["aisle_id", "aisle", "lane"],
    "stock_qty": ["stock_qty", "qty", "onhand", "on_hand", "balance", "units"],
    "pallet_case_pack": ["pallet_case_pack", "case_pack", "units_per_pallet", "pack_size"],
    "days_to_expiry": ["days_to_expiry", "exp_days", "shelf_life_left", "best_before_days"],
    "scan_verified": ["scan_verified", "verified", "scan_status", "barcode_ok"],
    "scan_error_rate": ["scan_error_rate", "error_rate", "noise_rate", "miss_rate"],
    "unit_value_usd": ["unit_value_usd", "unit_cost", "value_usd", "price"],
}


def _resolve_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Map messy legacy column headers to canonical schema names."""
    lower_map = {str(col).strip().lower().replace(" ", "_"): col for col in df.columns}
    renamed: dict[str, str] = {}
    for canonical, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in lower_map:
                renamed[lower_map[alias]] = canonical
                break
    return df.rename(columns=renamed)


def _parse_bool(val: Any, default: bool = True) -> bool:
    if pd.isna(val):
        return False
    if isinstance(val, bool):
        return val
    s = str(val).strip().lower()
    if s in {"1", "true", "yes", "y", "ok", "verified", "scanned", "pass"}:
        return True
    if s in {"0", "false", "no", "n", "miss", "missing", "unverified", "err", "fail", ""}:
        return False
    return default


def _infer_zone_coords(bin_id: str, idx: int) -> tuple[float, float, int]:
    """Deterministic fallback coordinates on the 100m x 80m floor when x/y are missing."""
    aisle = (zlib.crc32(bin_id.encode("utf-8")) + idx) % 10 + 1
    x = 24.0 + aisle * 7.0
    y = 12.0 + ((idx * 17) % 62)
    return float(min(96.0, x)), float(min(74.0, y)), int(aisle)


def compute_c_error(
    scan_error_rate: float,
    pallet_case_pack: int = 48,
    unit_value_usd: float = 3.5,
    lambda_err: float = 0.08,
) -> float:
    """Compute C_error risk penalty ($) proportional to barcode-mismatch probability."""
    pallet_value = max(25.0, float(pallet_case_pack) * float(unit_value_usd))
    # Cap penalty scale so extreme outliers stay numerically interpretable while still blocking pulls
    return round(float(lambda_err * scan_error_rate * min(pallet_value, 450.0)), 3)


def compute_ghost_inventory_drift(
    moves_per_shift: int,
    shifts: int = 30,
    miss_prob_without_qr: float = 0.065,
    miss_prob_with_qr: float = 0.0015,
    use_qr_checkin: bool = True,
) -> dict[str, Any]:
    """Model multi-shift location-entropy / ghost-inventory drift.

    Demonstrates mathematically why unconstrained dynamic moves (30+/shift)
    compound location errors over 30 shifts unless gated by <= 8 moves + QR check-in.
    """
    p_miss = miss_prob_with_qr if use_qr_checkin else miss_prob_without_qr
    trajectory = []
    # Assume 240 active surge/relocated pallet slots tracked in the dynamic window
    tracked_slots = 60 if use_qr_checkin else 180
    cumulative_errors = 0.0
    for s in range(1, shifts + 1):
        # Each unverified move risks mis-recording bin coordinates; QR resets/confirms moved slots
        new_errors = moves_per_shift * p_miss
        # Legacy manual spreadsheets only reconcile ~15% of drift per shift; QR reconciles 95% of surge bay
        reconcile_rate = 0.92 if use_qr_checkin else 0.14
        cumulative_errors = cumulative_errors * (1.0 - reconcile_rate) + new_errors
        accuracy_pct = max(55.0, min(99.95, 100.0 * (1.0 - cumulative_errors / max(tracked_slots, 1))))
        trajectory.append(
            {
                "shift": s,
                "accuracy_pct": round(accuracy_pct, 2),
                "expected_ghost_pallets": round(cumulative_errors, 2),
            }
        )
    return {
        "final_accuracy_pct": trajectory[-1]["accuracy_pct"] if trajectory else 100.0,
        "trajectory": trajectory,
    }


def parse_and_audit_csv(
    csv_bytes: bytes,
    lambda_err: float = 0.08,
    quarantine_threshold: float = 0.20,
) -> HygieneReport:
    """Ingest a messy legacy CSV export, flag hygiene issues, and compute C_error."""
    text = csv_bytes.decode("utf-8-sig", errors="replace")
    raw_df = pd.read_csv(io.StringIO(text))
    df = _resolve_columns(raw_df)

    issues: list[HygieneIssue] = []
    normalized_rows: list[ShiftInventoryRow] = []
    quarantined_skus: set[str] = set()
    c_error_by_sku: dict[str, float] = {}

    seen_bins: dict[str, str] = {}
    missing_scan_count = 0
    duplicate_bin_count = 0
    missing_expiry_count = 0

    for idx, row in df.iterrows():
        row_num = int(idx) + 1
        sku_id = str(row.get("sku_id", f"UNK-{row_num}")).strip()
        if not sku_id or sku_id.lower() == "nan":
            sku_id = f"UNK-{row_num}"

        sku_name = str(row.get("sku_name", f"SKU {sku_id}")).strip()
        if sku_name.lower() == "nan":
            sku_name = f"SKU {sku_id}"

        family = str(row.get("family", "DRY_RATIONS")).strip().upper()
        if family.lower() == "nan":
            family = "DRY_RATIONS"

        raw_temp = str(row.get("temp_zone", "AMBIENT")).strip().upper()
        temp_zone = "CHILLED" if raw_temp in {"CHILLED", "COLD", "FROZEN", "REFRIGERATED"} else "AMBIENT"

        raw_zone = str(row.get("zone", "STATIC_BC_CORE")).strip().upper()
        if raw_zone in {"STATIC_FAST_A", "FAST", "A"}:
            zone = "STATIC_FAST_A"
        elif raw_zone in {"COLD_PERISHABLE", "COLD", "CHILLED"} or temp_zone == "CHILLED":
            zone = "COLD_PERISHABLE"
            temp_zone = "CHILLED"
        elif raw_zone in {"ELASTIC_SURGE", "SURGE"}:
            zone = "ELASTIC_SURGE"
        else:
            zone = "STATIC_BC_CORE"

        bin_id = str(row.get("bin_id", "")).strip()
        if not bin_id or bin_id.lower() == "nan":
            bin_id = f"UNVERIFIED-BIN-{row_num}"
            issues.append(
                HygieneIssue(
                    row_index=row_num,
                    sku_id=sku_id,
                    sku_name=sku_name,
                    issue_type="MISSING_DIMENSIONS",
                    severity="WARN",
                    detail="Missing bin ID in CSV export; inferred floor coordinate.",
                )
            )

        if bin_id in seen_bins and not bin_id.startswith("UNVERIFIED"):
            duplicate_bin_count += 1
            issues.append(
                HygieneIssue(
                    row_index=row_num,
                    sku_id=sku_id,
                    sku_name=sku_name,
                    issue_type="DUPLICATE_BIN",
                    severity="QUARANTINE",
                    detail=f"Bin {bin_id} already claimed by {seen_bins[bin_id]} in shift export.",
                )
            )
            quarantined_skus.add(sku_id)
        else:
            seen_bins[bin_id] = sku_id

        raw_qty = pd.to_numeric(row.get("stock_qty", 0), errors="coerce")
        if pd.isna(raw_qty) or raw_qty < 0:
            issues.append(
                HygieneIssue(
                    row_index=row_num,
                    sku_id=sku_id,
                    sku_name=sku_name,
                    issue_type="NEGATIVE_OR_NULL_STOCK",
                    severity="QUARANTINE",
                    detail=f"Invalid stock quantity ({row.get('stock_qty')}); clamped to 0 and quarantined.",
                )
            )
            stock_qty = 0
            quarantined_skus.add(sku_id)
        else:
            stock_qty = int(raw_qty)

        scan_verified = _parse_bool(row.get("scan_verified", True), default=True)
        raw_err = pd.to_numeric(row.get("scan_error_rate", np.nan), errors="coerce")
        if not scan_verified:
            missing_scan_count += 1
            base_err = 0.26 if pd.isna(raw_err) else max(float(raw_err), 0.24)
            issues.append(
                HygieneIssue(
                    row_index=row_num,
                    sku_id=sku_id,
                    sku_name=sku_name,
                    issue_type="MISSING_SCAN",
                    severity="WARN",
                    detail=f"Unverified barcode scan at {bin_id}; elevated C_error penalty applied.",
                )
            )
        else:
            base_err = 0.015 if pd.isna(raw_err) else float(np.clip(raw_err, 0.0, 1.0))

        if base_err > quarantine_threshold:
            quarantined_skus.add(sku_id)
            issues.append(
                HygieneIssue(
                    row_index=row_num,
                    sku_id=sku_id,
                    sku_name=sku_name,
                    issue_type="DRIFT_QUARANTINE",
                    severity="QUARANTINE",
                    detail=f"Historical scan mismatch rate ({base_err:.0%}) exceeds {quarantine_threshold:.0%} safety cap.",
                )
            )

        raw_exp = pd.to_numeric(row.get("days_to_expiry", np.nan), errors="coerce")
        days_to_expiry = None if pd.isna(raw_exp) else max(0, int(raw_exp))
        if temp_zone == "CHILLED" and days_to_expiry is None:
            missing_expiry_count += 1
            days_to_expiry = 14
            issues.append(
                HygieneIssue(
                    row_index=row_num,
                    sku_id=sku_id,
                    sku_name=sku_name,
                    issue_type="MISSING_EXPIRY_ON_PERISHABLE",
                    severity="WARN",
                    detail="Chilled SKU missing expiry date; conservatively defaulted to 14 days for FEFO watch.",
                )
            )

        x_val = pd.to_numeric(row.get("x", np.nan), errors="coerce")
        y_val = pd.to_numeric(row.get("y", np.nan), errors="coerce")
        aisle_val = pd.to_numeric(row.get("aisle_id", np.nan), errors="coerce")
        if pd.isna(x_val) or pd.isna(y_val) or pd.isna(aisle_val):
            x_f, y_f, aisle_i = _infer_zone_coords(bin_id, row_num)
        else:
            x_f, y_f, aisle_i = float(x_val), float(y_val), int(aisle_val)

        case_pack = int(max(1, pd.to_numeric(row.get("pallet_case_pack", 48), errors="coerce") or 48))
        unit_val = float(max(0.5, pd.to_numeric(row.get("unit_value_usd", 3.5), errors="coerce") or 3.5))

        c_err = compute_c_error(base_err, case_pack, unit_val, lambda_err=lambda_err)
        if sku_id in quarantined_skus:
            c_err = max(c_err, 6.5)
        c_error_by_sku[sku_id] = c_err

        normalized_rows.append(
            ShiftInventoryRow(
                sku_id=sku_id,
                sku_name=sku_name,
                family=family,
                zone=zone,  # type: ignore[arg-type]
                temp_zone=temp_zone,  # type: ignore[arg-type]
                bin_id=bin_id,
                x=x_f,
                y=y_f,
                aisle_id=aisle_i,
                stock_qty=stock_qty,
                pallet_case_pack=case_pack,
                days_to_expiry=days_to_expiry,
                scan_verified=scan_verified,
                scan_error_rate=round(base_err, 4),
                unit_value_usd=unit_val,
            )
        )

    total = len(df)
    noise_rate = round(missing_scan_count / max(total, 1), 4)
    return HygieneReport(
        total_rows=total,
        valid_rows=len(normalized_rows) - len(quarantined_skus),
        quarantined_skus=sorted(quarantined_skus),
        missing_scan_count=missing_scan_count,
        duplicate_bin_count=duplicate_bin_count,
        missing_expiry_count=missing_expiry_count,
        overall_scan_noise_rate=noise_rate,
        issues=issues,
        c_error_by_sku=c_error_by_sku,
        normalized_rows=normalized_rows,
    )


def is_annual_flow_csv(csv_bytes: bytes) -> bool:
    """Detect whether an uploaded CSV is a multi-day historical Stock & Sales Flow file."""
    try:
        first_line = csv_bytes.decode("utf-8-sig", errors="replace").splitlines()[0].lower()
    except Exception:
        return False
    cols = {c.strip().replace(" ", "_") for c in first_line.split(",")}
    has_date = "date" in cols or "day" in cols
    has_flow = bool(cols & {"units_sold", "sold", "sales", "daily_sales", "outflow"})
    return has_date and has_flow


def parse_annual_flow_csv(csv_bytes: bytes, filename: str = "annual_flow.csv") -> dict[str, Any]:
    """Analyze a multi-day (e.g., 365-day) warehouse stock & sales flow CSV into SKU demand profiles."""
    text = csv_bytes.decode("utf-8-sig", errors="replace")
    raw_df = pd.read_csv(io.StringIO(text))
    raw_df.columns = [str(c).strip().lower().replace(" ", "_") for c in raw_df.columns]

    date_col = "date" if "date" in raw_df.columns else "day"
    sold_col = next((c for c in ["units_sold", "sold", "sales", "daily_sales", "outflow"] if c in raw_df.columns), "units_sold")
    stock_col = next((c for c in ["closing_stock", "stock_qty", "stock", "on_hand", "balance"] if c in raw_df.columns), None)
    fam_col = next((c for c in ["category", "family", "dept"] if c in raw_df.columns), None)
    temp_col = next((c for c in ["storage_type", "temp_zone", "temperature"] if c in raw_df.columns), None)
    pack_col = next((c for c in ["unit_pack", "case_pack", "pallet_case_pack", "box_size"] if c in raw_df.columns), None)
    cost_lkr_col = next((c for c in ["unit_cost_lkr", "cost_lkr", "price_lkr"] if c in raw_df.columns), None)
    cost_usd_col = next((c for c in ["unit_value_usd", "unit_cost", "price"] if c in raw_df.columns), None)
    lead_col = next((c for c in ["lead_time_days", "lead_time"] if c in raw_df.columns), None)
    exp_col = next((c for c in ["days_to_expiry", "exp_days", "shelf_life_days"] if c in raw_df.columns), None)
    id_col = next((c for c in ["sku_id", "sku", "item_code", "code"] if c in raw_df.columns), "sku_id")
    name_col = next((c for c in ["sku_name", "name", "product_name", "description"] if c in raw_df.columns), "sku_name")

    raw_df[date_col] = pd.to_datetime(raw_df[date_col], errors="coerce")
    raw_df = raw_df.dropna(subset=[date_col]).sort_values([id_col, date_col]).reset_index(drop=True)
    raw_df[sold_col] = pd.to_numeric(raw_df[sold_col], errors="coerce").fillna(0.0).clip(lower=0.0)
    if stock_col:
        raw_df[stock_col] = pd.to_numeric(raw_df[stock_col], errors="coerce").fillna(0.0).clip(lower=0.0)

    # Aggregate true trailing 14-day family lags from historical flow dates for LightGBM inference
    family_lags: dict[str, dict[str, float]] = {}
    if fam_col:
        tmp_fam = raw_df[[date_col, fam_col, sold_col]].copy()
        tmp_fam["_fam_norm"] = tmp_fam[fam_col].astype(str).str.strip().str.upper()
        all_days = pd.date_range(tmp_fam[date_col].min(), tmp_fam[date_col].max(), freq="D")
        grouped_fam = tmp_fam.groupby(["_fam_norm", date_col])[sold_col].sum()
        for fam_name in tmp_fam["_fam_norm"].unique():
            if not fam_name:
                continue
            fam_series = (
                grouped_fam.loc[fam_name].reindex(all_days, fill_value=0.0).astype(float)
                if fam_name in grouped_fam.index.get_level_values(0)
                else pd.Series([0.0] * len(all_days), index=all_days)
            )
            family_lags[fam_name] = {
                "lag_1": round(float(fam_series.iloc[-1]), 2),
                "lag_7": round(float(fam_series.iloc[-7]) if len(fam_series) >= 7 else float(fam_series.mean()), 2),
                "lag_14": round(float(fam_series.iloc[-14]) if len(fam_series) >= 14 else float(fam_series.mean()), 2),
                "roll_mean_7": round(max(1.0, float(fam_series.tail(7).mean())), 2),
                "roll_std_14": round(max(1.0, float(fam_series.tail(14).std(ddof=0))), 2),
            }

    items_out: list[dict[str, Any]] = []
    categories_seen: set[str] = set()
    total_annual_sold = int(round(float(raw_df[sold_col].sum())))
    unique_dates = raw_df[date_col].dt.strftime("%Y-%m-%d").unique()
    min_date = str(min(unique_dates)) if len(unique_dates) else ""
    max_date = str(max(unique_dates)) if len(unique_dates) else ""

    for idx, (sku_id_val, grp) in enumerate(raw_df.groupby(id_col, sort=False)):
        sku_id = str(sku_id_val).strip() or f"FLOW-{idx + 1:03d}"
        last_row = grp.iloc[-1]
        sku_name = str(last_row.get(name_col, sku_id)).strip() or sku_id
        fam = str(last_row.get(fam_col, "DRY_RATIONS")).strip().upper() if fam_col else "DRY_RATIONS"
        categories_seen.add(fam)

        raw_temp = str(last_row.get(temp_col, "AMBIENT")).strip().upper() if temp_col else "AMBIENT"
        temp_zone = "CHILLED" if raw_temp in {"CHILLED", "COLD", "FROZEN", "REFRIGERATED"} else "AMBIENT"

        sold_series = grp[sold_col]
        ann_avg = float(sold_series.mean())
        t30_avg = float(sold_series.tail(30).mean())
        t7_avg = float(sold_series.tail(7).mean())
        blended_daily = max(0.5, round(0.50 * t30_avg + 0.30 * t7_avg + 0.20 * ann_avg, 2))

        closing_stock = int(round(float(last_row[stock_col]))) if stock_col else int(round(blended_daily * 6))
        raw_pack = pd.to_numeric(last_row.get(pack_col, 12), errors="coerce") if pack_col else 12
        unit_pack = max(1, int(round(12 if pd.isna(raw_pack) else float(raw_pack))))
        raw_lead = pd.to_numeric(last_row.get(lead_col, 3), errors="coerce") if lead_col else 3
        lead_days = max(1, int(round(3 if pd.isna(raw_lead) else float(raw_lead))))
        raw_exp = pd.to_numeric(last_row.get(exp_col, np.nan), errors="coerce") if exp_col else np.nan
        days_exp = None if pd.isna(raw_exp) else max(1, int(round(float(raw_exp))))

        if cost_lkr_col and pd.notna(pd.to_numeric(last_row.get(cost_lkr_col), errors="coerce")):
            unit_val_usd = round(float(pd.to_numeric(last_row.get(cost_lkr_col))) / 300.0, 2)
        elif cost_usd_col and pd.notna(pd.to_numeric(last_row.get(cost_usd_col), errors="coerce")):
            unit_val_usd = round(float(pd.to_numeric(last_row.get(cost_usd_col))), 2)
        else:
            unit_val_usd = 2.5

        zone = "COLD_PERISHABLE" if temp_zone == "CHILLED" else ("STATIC_FAST_A" if blended_daily >= 35.0 else "STATIC_BC_CORE")
        aisle_id = 0 if zone != "STATIC_BC_CORE" else ((idx % 8) + 1)
        bin_id = f"COLD-{(idx % 12) + 1:02d}" if temp_zone == "CHILLED" else (f"FAST-{(idx % 16) + 1:02d}" if zone == "STATIC_FAST_A" else f"A{aisle_id:02d}-R{(idx % 20) + 1:02d}-L1")
        x_coord = 20.0 if zone != "STATIC_BC_CORE" else min(94.0, 42.0 + aisle_id * 6.5)
        y_coord = 60.0 if temp_zone == "CHILLED" else (32.0 if zone == "STATIC_FAST_A" else 14.0 + (idx % 10) * 5.5)

        items_out.append(
            {
                "sku_id": sku_id,
                "sku_name": sku_name,
                "family": fam,
                "zone": zone,
                "temp_zone": temp_zone,
                "aisle_id": aisle_id,
                "bin_id": bin_id,
                "x": round(x_coord, 2),
                "y": round(y_coord, 2),
                "stock_qty": closing_stock,
                "pallet_case_pack": unit_pack,
                "days_to_expiry": days_exp,
                "base_daily_demand": blended_daily,
                "scan_error_rate": 0.012,
                "unit_value_usd": unit_val_usd,
                "lead_time_days": lead_days,
            }
        )

    return {
        "items": items_out,
        "flow_summary": {
            "filename": filename,
            "total_rows": int(len(raw_df)),
            "days_analyzed": int(len(unique_dates)),
            "unique_skus": len(items_out),
            "categories_covered": len(categories_seen),
            "total_annual_units_sold": total_annual_sold,
            "date_range": f"{min_date} to {max_date}" if min_date else "Full Year",
            "family_lags": family_lags,
        },
    }

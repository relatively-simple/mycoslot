"""Pydantic schemas for MycoSlot CSV Hygiene Gate and 10-second QR Check-In."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field


class ShiftInventoryRow(BaseModel):
    """Normalized inventory record parsed from messy legacy WMS/Excel CSV exports."""

    sku_id: str
    sku_name: str
    family: str
    zone: Literal["STATIC_FAST_A", "STATIC_BC_CORE", "COLD_PERISHABLE", "ELASTIC_SURGE"]
    temp_zone: Literal["AMBIENT", "CHILLED"] = "AMBIENT"
    bin_id: str
    x: float
    y: float
    aisle_id: int
    stock_qty: int = Field(ge=0)
    pallet_case_pack: int = Field(default=48, ge=1)
    days_to_expiry: Optional[int] = None
    scan_verified: bool = True
    scan_error_rate: float = Field(default=0.02, ge=0.0, le=1.0)
    unit_value_usd: float = Field(default=3.5, ge=0.0)


class HygieneIssue(BaseModel):
    """Single data-quality or drift anomaly flagged by the Hygiene Gate."""

    row_index: int
    sku_id: str
    sku_name: str = ""
    issue_type: Literal[
        "MISSING_SCAN",
        "DUPLICATE_BIN",
        "NEGATIVE_OR_NULL_STOCK",
        "MISSING_EXPIRY_ON_PERISHABLE",
        "MISSING_DIMENSIONS",
        "DRIFT_QUARANTINE",
    ]
    severity: Literal["WARN", "QUARANTINE"]
    detail: str


class HygieneReport(BaseModel):
    """Summary of CSV ingestion, quarantine decisions, and C_error penalties."""

    total_rows: int
    valid_rows: int
    quarantined_skus: list[str]
    missing_scan_count: int
    duplicate_bin_count: int
    missing_expiry_count: int
    overall_scan_noise_rate: float
    issues: list[HygieneIssue]
    c_error_by_sku: dict[str, float]
    normalized_rows: list[ShiftInventoryRow]


class QRCheckInRequest(BaseModel):
    """Payload sent when a floor operator completes the 10-second QR check-in."""

    shift_id: str
    sku_id: str
    target_surge_bay: str
    scanned_code: str
    operator_note: str = "Verified via 10-sec mobile QR check-in"


class QRCheckInRecord(BaseModel):
    """Auditable log entry confirming physical pallet placement in Elastic Surge Zone."""

    shift_id: str
    sku_id: str
    target_surge_bay: str
    verified: bool
    timestamp: datetime
    surge_accuracy_pct: float

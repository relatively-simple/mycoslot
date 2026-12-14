"""FastAPI Backend & Static SPA Host for MycoSlot Warehouse AI."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import csv
import hmac
import io
import json
import os
from pathlib import Path
from typing import Any, AsyncIterator, Optional
from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.db.database import (
    DB_IS_EPHEMERAL_FALLBACK,
    clear_kv_state,
    get_active_layout,
    get_catalog_qr_samples,
    get_inventory_summary,
    get_kv_state,
    get_layout_templates,
    get_recent_scans,
    get_recommendations,
    init_db,
    overlay_csv_into_db,
    record_qr_scan,
    replace_inventory_with_flow_items,
    reset_full_setup,
    reset_inventory_from_parquet,
    save_layout,
    set_kv_state,
    update_recommendation_status,
    upsert_inventory_table_items,
)
from backend.ingestion.hygiene import is_annual_flow_csv, parse_and_audit_csv, parse_annual_flow_csv
from backend.sensing.colombo_live import list_locations, search_locations
from backend.sensing.live_ai_planner import USD_TO_LKR, generate_live_warehouse_plan
from backend.sensing.llm_surroundings_agent import get_ai_engine_status, set_gemini_api_key
from backend.sensing.news_rss_agent import fetch_live_sri_lanka_news
from backend.simulator.grid_pathfinder import analyze_shelf_access


ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DATA_PROCESSED = ROOT_DIR / "data" / "processed"
SAMPLES_DIR = ROOT_DIR / "data" / "samples"
FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"

MAX_UPLOAD_CSV_BYTES = 15 * 1024 * 1024
_DEFAULT_HYGIENE_STATE: dict[str, Any] = {
    "filename": None,
    "hygiene_summary": None,
    "flow_summary": None,
}


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db(force=True)
    yield


_DEFAULT_CORS_ORIGINS = [
    "https://nexus-61613aff.fastapicloud.dev",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:5173",
    "http://localhost:5173",
]


def _get_allowed_origins() -> list[str]:
    raw = (os.getenv("MYCOSLOT_CORS_ORIGINS") or "").strip()
    if raw:
        return [o.strip() for o in raw.split(",") if o.strip()]
    return list(_DEFAULT_CORS_ORIGINS)


def _verify_optional_admin_token(x_admin_token: Optional[str] = Header(default=None)) -> None:
    expected = (os.getenv("MYCOSLOT_ADMIN_TOKEN") or "").strip()
    if expected and not hmac.compare_digest(x_admin_token or "", expected):
        raise HTTPException(status_code=401, detail="Valid X-Admin-Token header required.")


app = FastAPI(
    title="MycoSlot — AI Warehouse Slotting, Stocking & Trip Optimizer",
    version="4.1.0",
    description="SQLite-backed custom warehouse grid, A* dual-graph routing, mobile QR stock tracking, and live surroundings AI.",
    lifespan=lifespan,
)

app.add_middleware(GZipMiddleware, minimum_size=1000)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_allowed_origins(),
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-Admin-Token"],
)


def _get_hygiene_state() -> dict[str, Any]:
    state = get_kv_state("hygiene_state", default=None)
    return state if isinstance(state, dict) else dict(_DEFAULT_HYGIENE_STATE)


def _set_hygiene_state(filename: str | None, hygiene_summary: Any, flow_summary: Any) -> None:
    set_kv_state(
        "hygiene_state",
        {"filename": filename, "hygiene_summary": hygiene_summary, "flow_summary": flow_summary},
    )


class LivePlanRequest(BaseModel):
    location_id: str = "colombo_kelaniya"
    weather_profile: str = "live"
    rain_override_mm: Optional[float] = Field(default=None, ge=0.0, le=200.0)
    temp_override_c: Optional[float] = Field(default=None, ge=15.0, le=45.0)
    festival_promo_active: bool = False
    b2b_promo_families: list[str] = Field(default_factory=list)
    active_signal_ids: Optional[list[str]] = None
    port_delay_active: bool = False
    operational_note: str = ""
    max_rearrangements: int = Field(default=8, ge=1, le=25)
    min_payback_days: int = Field(default=4, ge=2, le=10)
    c_labor_usd: float = Field(default=15.0, ge=2.0, le=100.0)
    c_move_usd: float = Field(default=3.0, ge=0.5, le=25.0)
    tau_usd: float = Field(default=4.0, ge=0.0, le=50.0)


class SaveLayoutRequest(BaseModel):
    name: str = "My Warehouse Floorplan"
    location_id: str = "colombo_kelaniya"
    grid: list[list[str]]
    shelf_meta: dict[str, Any] = Field(default_factory=dict)
    profile: dict[str, Any] = Field(default_factory=dict)
    setup_complete: bool = True


class AnalyzeLayoutRequest(BaseModel):
    grid: list[list[str]]
    shelf_meta: dict[str, Any] = Field(default_factory=dict)


class InventoryRowInput(BaseModel):
    sku_id: Optional[str] = None
    sku_name: str
    family: str = "DRY_RATIONS"
    stock_qty: int = Field(default=50, ge=0, le=100000)
    base_daily_demand: float = Field(default=10.0, ge=0.1, le=10000.0)
    temp_zone: str = "AMBIENT"


class UpsertInventoryTableRequest(BaseModel):
    items: list[InventoryRowInput]


class AIConfigRequest(BaseModel):
    gemini_api_key: str = ""


class PhoneQRScanRequest(BaseModel):
    sku_id: str
    action: str = Field(pattern="^(RECEIVE|DISPATCH)$")
    qty: int = Field(default=12, ge=1, le=500)
    client_scan_id: Optional[str] = Field(default=None, max_length=64)


class ApproveShiftRequest(BaseModel):
    shift_id: str
    supervisor_name: str = "Warehouse Shift Supervisor"
    approved_moves_count: int = 0


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "MycoSlot AI Warehouse Optimizer",
        "models_ready": (DATA_PROCESSED / "models" / "lgb_q50.joblib").exists(),
        "data_ready": (DATA_PROCESSED / "sku_catalog.parquet").exists(),
        "frontend_built": (FRONTEND_DIST / "index.html").exists(),
        "db_ephemeral_fallback": DB_IS_EPHEMERAL_FALLBACK,
    }


@app.get("/api/locations")
def get_locations() -> dict[str, Any]:
    return {"locations": list_locations()}


@app.get("/api/locations/search")
def api_search_locations(q: str = "") -> dict[str, Any]:
    return {"locations": search_locations(q)}


@app.get("/api/news")
def get_news(refresh: bool = False) -> dict[str, Any]:
    return fetch_live_sri_lanka_news(force_refresh=refresh)


@app.get("/api/layout")
def api_get_layout() -> dict[str, Any]:
    return get_active_layout()


@app.get("/api/layout/templates")
def api_get_layout_templates() -> dict[str, Any]:
    return {"templates": get_layout_templates()}


@app.post("/api/layout")
def api_save_layout(req: SaveLayoutRequest, _: None = Depends(_verify_optional_admin_token)) -> dict[str, Any]:
    try:
        saved = save_layout(
            grid=req.grid,
            name=req.name,
            location_id=req.location_id,
            setup_complete=req.setup_complete,
            shelf_meta=req.shelf_meta,
            profile=req.profile,
        )
        return saved
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/layout/analyze")
def api_analyze_layout(req: AnalyzeLayoutRequest) -> dict[str, Any]:
    return analyze_shelf_access(req.grid, shelf_meta=req.shelf_meta)


@app.get("/api/inventory/summary")
def api_inventory_summary() -> dict[str, Any]:
    return get_inventory_summary()


@app.post("/api/inventory/table")
def api_upsert_inventory_table(req: UpsertInventoryTableRequest) -> dict[str, Any]:
    return upsert_inventory_table_items([item.model_dump() for item in req.items])


@app.get("/api/recommendations")
def api_get_recommendations() -> dict[str, Any]:
    return {"recommendations": get_recommendations()}


@app.post("/api/recommendations/{rec_id}/apply")
def api_apply_recommendation(rec_id: int) -> dict[str, Any]:
    try:
        return update_recommendation_status(rec_id, "APPLIED")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/recommendations/{rec_id}/dismiss")
def api_dismiss_recommendation(rec_id: int) -> dict[str, Any]:
    try:
        return update_recommendation_status(rec_id, "DISMISSED")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/ai/config")
def api_get_ai_config() -> dict[str, Any]:
    return get_ai_engine_status()


@app.post("/api/ai/config")
def api_set_ai_config(req: AIConfigRequest, _: None = Depends(_verify_optional_admin_token)) -> dict[str, Any]:
    return set_gemini_api_key(req.gemini_api_key)


@app.post("/api/plan")
def api_plan(req: LivePlanRequest) -> dict[str, Any]:
    hstate = _get_hygiene_state()
    plan = generate_live_warehouse_plan(
        location_id=req.location_id,
        weather_profile=req.weather_profile,
        rain_override_mm=req.rain_override_mm,
        temp_override_c=req.temp_override_c,
        festival_promo_active=req.festival_promo_active,
        b2b_promo_families=req.b2b_promo_families,
        active_signal_ids=req.active_signal_ids,
        port_delay_active=req.port_delay_active,
        operational_note=req.operational_note,
        max_rearrangements=req.max_rearrangements,
        min_payback_days=req.min_payback_days,
        c_labor_usd=req.c_labor_usd,
        c_move_usd=req.c_move_usd,
        tau_usd=req.tau_usd,
        hygiene_summary=hstate.get("hygiene_summary"),
        flow_summary=hstate.get("flow_summary"),
    )
    plan["active_csv_filename"] = hstate.get("filename")
    plan["flow_analysis_summary"] = hstate.get("flow_summary")
    return plan


@app.post("/api/qr/scan")
def api_qr_scan(req: PhoneQRScanRequest) -> dict[str, Any]:
    try:
        result = record_qr_scan(
            sku_id=req.sku_id,
            action=req.action,
            qty=req.qty,
            client_scan_id=req.client_scan_id,
        )
        recent = get_recent_scans(limit=15)
        return {**result, **recent}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/qr/recent")
def api_qr_recent(limit: int = Query(default=15, ge=1, le=200)) -> dict[str, Any]:
    return get_recent_scans(limit=limit)


@app.get("/api/qr/catalog-codes")
def api_qr_catalog_codes(limit: int = Query(default=16, ge=1, le=100)) -> dict[str, Any]:
    return {"items": get_catalog_qr_samples(limit=limit)}


def _apply_csv_bytes(raw_bytes: bytes, filename: str, params: LivePlanRequest) -> dict[str, Any]:
    if not raw_bytes or not raw_bytes.strip():
        raise HTTPException(status_code=400, detail="Uploaded CSV file is empty.")
    try:
        annual_flow = is_annual_flow_csv(raw_bytes)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid CSV file: {exc}") from exc

    if annual_flow:
        try:
            parsed_flow = parse_annual_flow_csv(raw_bytes, filename=filename)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not parse annual flow CSV: {exc}") from exc
        replace_inventory_with_flow_items(parsed_flow["items"])
        _set_hygiene_state(filename, None, parsed_flow["flow_summary"])
        plan = generate_live_warehouse_plan(
            location_id=params.location_id,
            weather_profile=params.weather_profile,
            rain_override_mm=params.rain_override_mm,
            temp_override_c=params.temp_override_c,
            festival_promo_active=params.festival_promo_active,
            b2b_promo_families=params.b2b_promo_families,
            active_signal_ids=params.active_signal_ids,
            port_delay_active=params.port_delay_active,
            operational_note=params.operational_note,
            max_rearrangements=params.max_rearrangements,
            min_payback_days=params.min_payback_days,
            c_labor_usd=params.c_labor_usd,
            c_move_usd=params.c_move_usd,
            tau_usd=params.tau_usd,
            hygiene_summary=None,
            flow_summary=parsed_flow["flow_summary"],
        )
        plan["active_csv_filename"] = filename
        plan["flow_analysis_summary"] = parsed_flow["flow_summary"]
        return plan

    try:
        report = parse_and_audit_csv(raw_bytes)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid warehouse CSV format: {exc}") from exc
    if report.total_rows == 0:
        raise HTTPException(status_code=400, detail="Uploaded CSV contains no valid data rows.")
    hygiene_summary = {
        "filename": filename,
        "total_rows": report.total_rows,
        "valid_rows": report.valid_rows,
        "quarantined_skus": report.quarantined_skus,
        "missing_scan_count": report.missing_scan_count,
        "duplicate_bin_count": report.duplicate_bin_count,
        "missing_expiry_count": report.missing_expiry_count,
        "overall_scan_noise_rate": report.overall_scan_noise_rate,
        "issues": [i.model_dump() for i in report.issues[:25]],
    }
    _set_hygiene_state(filename, hygiene_summary, None)
    overlay_csv_into_db([r.model_dump() for r in report.normalized_rows])

    plan = generate_live_warehouse_plan(
        location_id=params.location_id,
        weather_profile=params.weather_profile,
        rain_override_mm=params.rain_override_mm,
        temp_override_c=params.temp_override_c,
        festival_promo_active=params.festival_promo_active,
        b2b_promo_families=params.b2b_promo_families,
        active_signal_ids=params.active_signal_ids,
        port_delay_active=params.port_delay_active,
        operational_note=params.operational_note,
        max_rearrangements=params.max_rearrangements,
        min_payback_days=params.min_payback_days,
        c_labor_usd=params.c_labor_usd,
        c_move_usd=params.c_move_usd,
        tau_usd=params.tau_usd,
        hygiene_summary=hygiene_summary,
    )
    plan["active_csv_filename"] = filename
    plan["flow_analysis_summary"] = None
    return plan


@app.post("/api/upload-csv")
async def api_upload_csv(
    file: UploadFile = File(...),
    location_id: str = "colombo_kelaniya",
    weather_profile: str = "live",
    festival_promo_active: bool = False,
    max_rearrangements: int = 8,
    _: None = Depends(_verify_optional_admin_token),
) -> dict[str, Any]:
    raw_bytes = await file.read(MAX_UPLOAD_CSV_BYTES + 1)
    if len(raw_bytes) > MAX_UPLOAD_CSV_BYTES:
        raise HTTPException(status_code=413, detail="CSV upload exceeds 15 MB limit.")
    params = LivePlanRequest(
        location_id=location_id,
        weather_profile=weather_profile,
        festival_promo_active=festival_promo_active,
        max_rearrangements=max_rearrangements,
    )
    return await run_in_threadpool(_apply_csv_bytes, raw_bytes, file.filename or "uploaded_stock.csv", params)


@app.post("/api/load-sample-csv/{sample_name}")
def api_load_sample_csv(
    sample_name: str,
    location_id: str = "colombo_kelaniya",
    weather_profile: str = "live",
    festival_promo_active: bool = False,
    max_rearrangements: int = 8,
) -> dict[str, Any]:
    safe_name = Path(sample_name).name
    path = SAMPLES_DIR / safe_name
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Sample CSV not found: {safe_name}")
    params = LivePlanRequest(
        location_id=location_id,
        weather_profile=weather_profile,
        festival_promo_active=festival_promo_active,
        max_rearrangements=max_rearrangements,
    )
    return _apply_csv_bytes(path.read_bytes(), safe_name, params)


@app.get("/api/samples/annual-flow-csv")
def api_download_annual_flow_csv() -> Any:
    """Download the realistic 365-day Sri Lankan Annual Warehouse Flow CSV (100 SKUs x 365 days)."""
    path = SAMPLES_DIR / "sri_lanka_annual_warehouse_flow_2025.csv"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Annual flow CSV not generated yet.")
    return FileResponse(
        str(path),
        media_type="text/csv",
        filename="sri_lanka_annual_warehouse_flow_2025.csv",
    )


@app.post("/api/load-sample-flow")
def api_load_sample_flow(
    location_id: str = "colombo_kelaniya",
    weather_profile: str = "live",
    festival_promo_active: bool = False,
    max_rearrangements: int = 8,
) -> dict[str, Any]:
    """Load & analyze the 365-day Sri Lankan Annual Warehouse Flow CSV directly into SQLite."""
    path = SAMPLES_DIR / "sri_lanka_annual_warehouse_flow_2025.csv"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Annual flow CSV not found.")
    params = LivePlanRequest(
        location_id=location_id,
        weather_profile=weather_profile,
        festival_promo_active=festival_promo_active,
        max_rearrangements=max_rearrangements,
    )
    return _apply_csv_bytes(path.read_bytes(), path.name, params)


@app.get("/api/purchase-plan/export")
def api_export_purchase_plan_csv(
    location_id: str = "colombo_kelaniya",
    weather_profile: str = "live",
    festival_promo_active: bool = False,
    active_signal_ids: Optional[str] = None,
    operational_note: str = "",
) -> PlainTextResponse:
    """Export the live Demand-Based Box/Case Purchasing Plan as a downloadable CSV."""
    sig_list = [s.strip() for s in active_signal_ids.split(",") if s.strip()] if active_signal_ids is not None else None
    hstate = _get_hygiene_state()
    plan = generate_live_warehouse_plan(
        location_id=location_id,
        weather_profile=weather_profile,
        festival_promo_active=festival_promo_active,
        active_signal_ids=sig_list,
        operational_note=operational_note,
        hygiene_summary=hstate.get("hygiene_summary"),
        flow_summary=hstate.get("flow_summary"),
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "SKU_ID",
            "Product",
            "Category",
            "Storage_Type",
            "Units_Per_Box",
            "Current_Stock_Boxes",
            "Current_Stock_Units",
            "Predicted_14d_Boxes",
            "Predicted_14d_Units",
            "Action",
            "Recommended_Boxes_To_Buy",
            "Recommended_Units_To_Buy",
            "Est_Cost_LKR",
            "Driver",
        ]
    )
    for row in plan.get("demand_purchase_plan", []):
        writer.writerow(
            [
                row["sku_id"],
                row["sku_name"],
                row["category_label"],
                row["temp_zone"],
                row["units_per_box"],
                row["current_stock_boxes"],
                row["current_stock_units"],
                row["predicted_14d_boxes"],
                row["predicted_14d_units"],
                row["action"],
                row["recommended_boxes_to_buy"],
                row["recommended_units_to_buy"],
                round(float(row["estimated_cost_usd"]) * USD_TO_LKR),
                row["driver_reason"],
            ]
        )
    return PlainTextResponse(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="mycoslot_purchase_order.csv"'},
    )


@app.post("/api/reset-inventory")
def api_reset_inventory(
    req: LivePlanRequest,
    _: None = Depends(_verify_optional_admin_token),
) -> dict[str, Any]:
    clear_kv_state("hygiene_state")
    reset_inventory_from_parquet()
    return api_plan(req)


@app.post("/api/setup/reset")
def api_reset_setup(_: None = Depends(_verify_optional_admin_token)) -> dict[str, Any]:
    """Reset layout, stock, scans, and alerts to fresh first-time onboarding state."""
    clear_kv_state()
    reset_full_setup()
    return api_plan(LivePlanRequest(location_id="colombo_kelaniya", weather_profile="live"))


@app.post("/api/shift/approve")
def api_approve_shift(
    req: ApproveShiftRequest,
    _: None = Depends(_verify_optional_admin_token),
) -> dict[str, Any]:
    rec = {
        "shift_id": req.shift_id,
        "supervisor_name": req.supervisor_name,
        "approved_moves_count": req.approved_moves_count,
        "approved_at": datetime.now(timezone.utc).isoformat(),
        "status": "APPROVED_FOR_FLOOR",
    }
    approvals = get_kv_state("shift_approvals", default={})
    if not isinstance(approvals, dict):
        approvals = {}
    approvals[req.shift_id] = rec
    set_kv_state("shift_approvals", approvals)
    return rec


@app.get("/api/model-audit")
def api_model_audit() -> dict[str, Any]:
    audit_path = DATA_PROCESSED / "model_audit.json"
    if not audit_path.exists():
        raise HTTPException(status_code=503, detail="Model audit not built yet. Run scripts/build_dataset.py.")
    return json.loads(audit_path.read_text(encoding="utf-8"))


if FRONTEND_DIST.exists() and (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")


@app.get("/{full_path:path}")
def serve_spa(full_path: str) -> Any:
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found")
    # Serve root-level built static assets (e.g. favicon.svg) directly
    if full_path and "/" not in full_path and "\\" not in full_path:
        static_candidate = FRONTEND_DIST / full_path
        if static_candidate.is_file():
            return FileResponse(str(static_candidate))
    index_file = FRONTEND_DIST / "index.html"
    if index_file.exists():
        return FileResponse(
            str(index_file),
            headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
        )
    return {
        "message": "MycoSlot AI API is running. Build frontend (npm run build in frontend/) to serve UI."
    }

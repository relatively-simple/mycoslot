export type CurrencyMode = 'LKR' | 'USD';

export interface WarehouseLocation {
  location_id: string;
  name: string;
  region: string;
  country?: string;
  lat: number;
  lon: number;
}

export interface LayoutTemplate {
  template_id: string;
  name: string;
  description: string;
  rows: number;
  cols: number;
  cell_size_m: number;
  grid: string[][];
}

export interface DailyWeather {
  date: string;
  precip_mm: number;
  temp_max_c: number;
  weather_flag: string;
}

export interface HorizonAnalysis {
  today_rain_mm: number;
  next_3d_rain_mm: number;
  forward_rain_total_mm: number;
  forward_days_4_to_14_rain_mm: number;
  forward_wet_days_count: number;
  forward_hot_days_count: number;
  avg_forward_temp_c: number;
  regime_label: string;
  persistence_explanation: string;
}

export interface NewsSignal {
  signal_id: string;
  factor_type: string;
  factor_label: string;
  headline: string;
  source: string;
  published: string;
  url: string;
  persists_days: number;
  lead_time_buffer_days: number;
  affected_families: string[];
  direction: string;
  impact_summary: string;
  active_by_default: boolean;
  live_rss: boolean;
}

export interface FamilyForecast {
  family: string;
  baseline_daily_units: number;
  q20_daily_units: number;
  q50_daily_units: number;
  q85_daily_units: number;
  seven_day_total_q50: number;
  seven_day_total_q85: number;
  surge_ratio: number;
  confidence_p: number;
  sustained_future_days: number;
  relocation_eligible: boolean;
  driver_reason: string;
}

export interface FastSellingProduct {
  sku_id: string;
  sku_name: string;
  family: string;
  temp_zone: string;
  bin_id: string;
  live_stock_qty: number;
  scanned_out_today: number;
  scanned_in_today: number;
  ai_daily_velocity: number;
  ai_7d_expected_need: number;
  days_of_cover: number;
  expected_stock_to_buy: number;
  abc_class?: 'A' | 'B' | 'C';
  forecast_method?: 'LIGHTGBM_ML' | 'ALGORITHMIC_EWMA';
  driver: string;
}

export interface ShelfCellModel {
  r: number;
  c: number;
  access_mode: 'ONE_SIDED' | 'TWO_SIDED' | 'BLOCKED';
  open_sides: Array<'N' | 'S' | 'E' | 'W'>;
  auto_open_sides: Array<'N' | 'S' | 'E' | 'W'>;
  forklift_accessible: boolean;
  layers?: number;
  needs_forklift?: boolean;
  forklift_mismatch?: boolean;
  tier: 'HEAVY_BASE' | 'STANDARD_MID' | 'FRAGILE_TOP';
}

export interface ShelfModelSummary {
  total_shelves: number;
  one_sided_count: number;
  two_sided_count: number;
  blocked_count: number;
  blocked_cells: string[];
  forklift_accessible_count: number;
  human_only_count: number;
  multi_layer_count?: number;
  forklift_mismatch_count?: number;
  cold_cells_count: number;
  cooler_doors_count: number;
  usable_pick_faces: number;
}

export interface IntakeAdjustment {
  family: string;
  label: string;
  action: 'INCREASE_ORDER' | 'REDUCE_INTAKE' | 'HOLD';
  multiplier: number;
  delta_pct: number;
  reason: string;
}

export interface AISurroundingsBrief {
  gemini_configured: boolean;
  mode: string;
  mode_label: string;
  executive_brief: string;
  intake_adjustments: IntakeAdjustment[];
  news_factors_considered: number;
}

export interface RecommendationItem {
  id: number;
  rec_key: string;
  rec_type: 'LAYOUT_SHIFT' | 'REDUCE_INTAKE' | 'INCREASE_ORDER' | 'SHELF_BLOCKED';
  title: string;
  summary: string;
  sku_id: string | null;
  family: string | null;
  status: 'PENDING' | 'APPLIED' | 'DISMISSED';
  created_at: string;
  updated_at: string;
}

export interface StockSummary {
  total_skus: number;
  total_units: number;
  chilled_skus: number;
  ambient_skus: number;
  families: Array<{
    family: string;
    sku_count: number;
    units: number;
    avg_daily_demand: number;
  }>;
  top_items: Array<{
    sku_id: string;
    sku_name: string;
    family: string;
    temp_zone: string;
    zone: string;
    bin_id: string;
    stock_qty: number;
    base_daily_demand: number;
    scanned_out_today: number;
  }>;
}

export interface DemandPurchaseItem {
  sku_id: string;
  sku_name: string;
  family: string;
  category_label: string;
  temp_zone: string;
  units_per_box: number;
  current_stock_units: number;
  current_stock_boxes: number;
  daily_sales_rate: number;
  predicted_14d_units: number;
  predicted_14d_boxes: number;
  recommended_boxes_to_buy: number;
  recommended_units_to_buy: number;
  action: 'BUY_NOW' | 'REDUCE_INTAKE' | 'HOLD_OK';
  surge_delta_pct: number;
  estimated_cost_usd: number;
  forecast_method: 'LIGHTGBM_ML' | 'ALGORITHMIC_EWMA';
  driver_reason: string;
}

export interface FlowAnalysisSummary {
  filename: string;
  total_rows: number;
  days_analyzed: number;
  unique_skus: number;
  categories_covered: number;
  total_annual_units_sold: number;
  date_range: string;
}

export interface ScanEvent {
  id: number;
  sku_id: string;
  sku_name: string;
  action: 'RECEIVE' | 'DISPATCH';
  qty: number;
  new_stock_qty: number;
  scanned_at: string;
}

export interface LayoutMove {
  sku_id: string;
  sku_name: string;
  family: string;
  temp_zone: string;
  source_bin: string;
  target_surge_bay: string;
  target_x: number;
  target_y: number;
  from_x: number;
  from_y: number;
  aisle_id: number;
  p_i: number;
  delta_t_pick_hours: number;
  gross_savings_usd: number;
  c_move_t2_usd: number;
  c_congestion_usd: number;
  c_error_usd: number;
  net_gain_selected_usd: number;
  weather_driver: string;
  sustained_future_days: number;
  ergonomic_tier: string;
  co_pick_group: string;
  predicted_7d_units: number;
  decision: string;
  waypoints?: TripWaypoint[];
}

export interface TripWaypoint {
  x: number;
  y: number;
  label: string;
}

export interface ScheduledTrip {
  trip_id: string;
  trip_type: string;
  vehicle?: string;
  summary: string;
  aisles_locked: number[];
  waypoints: TripWaypoint[];
  distance_m: number;
  unoptimized_m?: number;
  saved_m?: number;
  duration_min: number;
  window_slot: number;
  time_window: string;
  congestion_wait_min: number;
}

export interface CoolerBatch {
  batch_id: string;
  time_window: string;
  order_lines_count: number;
  staging_tasks: string[];
  sample_items: string[];
  airlock_buffer: string;
  door_open_seconds: number;
  waypoints: TripWaypoint[];
}

export interface ActiveTraceRoute {
  id: string;
  title: string;
  color: string;
  waypoints: TripWaypoint[];
}

export interface WarehousePlanResponse {
  generated_at: string;
  shift_id: string;
  active_csv_filename: string | null;
  flow_analysis_summary?: FlowAnalysisSummary | null;
  location: {
    location_id: string;
    location_name: string;
    region: string;
    coordinates: string;
  };
  layout_grid: {
    name: string;
    rows: number;
    cols: number;
    cell_size_m: number;
    setup_complete: boolean;
    grid: string[][];
    shelf_meta?: Record<string, { open_sides?: string[]; access_mode?: string; layers?: number; tier?: string }>;
    profile?: { forklift_count?: number; worker_count?: number; shift_hours?: number };
    shelf_model?: {
      shelves: Record<string, ShelfCellModel>;
      summary: ShelfModelSummary;
    };
    surge_shelf_rcs: [number, number][];
  };
  ai_surroundings?: AISurroundingsBrief;
  forecast_mode_notice?: {
    cold_start_sku_count: number;
    primary_model: string;
    fallback_algorithm: string;
    warning: string | null;
  };
  recommendations?: RecommendationItem[];
  weather: {
    source: string;
    weather_profile: string;
    live_api: boolean;
    is_adjusted: boolean;
    summary_7d: {
      total_rain_mm: number;
      peak_daily_rain_mm: number;
      avg_max_temp_c: number;
    };
    horizon_analysis: HorizonAnalysis;
    daily_forecast: DailyWeather[];
  };
  news_feed: {
    feed_source: string;
    live_rss: boolean;
    active_signal_ids: string[];
    signals: NewsSignal[];
  };
  operational_signal: {
    event_category: string;
    direction: string;
    affected_families: string[];
    calibrated_confidence_p: number;
    rationale: string;
  } | null;
  parameters: {
    c_labor_usd: number;
    c_move_usd: number;
    tau_usd: number;
    max_rearrangements: number;
    min_payback_days: number;
    festival_promo_active: boolean;
    b2b_promo_families: string[];
    extra_lead_time_days: number;
    usd_to_lkr: number;
  };
  summary_kpis: {
    total_skus_monitored: number;
    direct_lorry_drops: number;
    gated_rack_pulls: number;
    total_layout_updates: number;
    suppressed_transient_count: number;
    static_racks_preserved_pct: number;
    estimated_3day_net_savings_usd: number;
    restock_alerts_count: number;
    fefo_expiry_alerts_count: number;
    cold_airlock_staged_count: number;
    deadhead_saved_pct: number;
    deadhead_meters_saved: number;
    aisle_wait_minutes: number;
    aisle_conflicts: number;
    batched_door_openings: number;
    door_openings_saved: number;
    door_reduction_pct: number;
    thermal_open_minutes_saved: number;
    total_scans_logged: number;
  };
  ai_family_forecasts: FamilyForecast[];
  fast_selling_products: FastSellingProduct[];
  demand_purchase_plan?: DemandPurchaseItem[];
  recent_scans: ScanEvent[];
  last_scan_id: number;
  layout_plan: {
    tier1_inbound: LayoutMove[];
    tier2_pulls: LayoutMove[];
    suppressed_transient_skus: Array<{
      sku_id: string;
      sku_name: string;
      family: string;
      source_bin: string;
      reason: string;
    }>;
    occupied_surge_bays: Array<{
      bay_id: string;
      x: number;
      y: number;
      sku_id: string;
      sku_name: string;
      family: string;
      ergonomic_tier: string;
      co_pick_group: string;
      tier: number;
    }>;
    metabolic_ledger: Array<LayoutMove & { net_gain_t2_usd: number }>;
    solver_time_ms: number;
  };
  stocking_and_fefo: {
    fefo_rescue_alerts: Array<{
      sku_id: string;
      sku_name: string;
      family: string;
      temp_zone: string;
      bin_id: string;
      stock_qty: number;
      days_to_expiry: number;
      days_of_supply_at_current_rate: number;
      units_at_risk: number;
      urgency: string;
      recommended_action: string;
    }>;
    cold_front_staging: Array<{
      sku_id: string;
      sku_name: string;
      from_bin: string;
      to_cold_staging: string;
      note: string;
    }>;
    supplier_po_alerts: Array<{
      sku_id: string;
      sku_name: string;
      family: string;
      current_stock: number;
      on_order_qty: number;
      lead_time_days: number;
      q85_lead_demand: number;
      recommended_po_units: number;
      weather_driver: string;
      estimated_order_cost_usd: number;
    }>;
  };
  trip_plan: {
    summary: {
      forklift_loops_count: number;
      picker_waves_count: number;
      unoptimized_forklift_m: number;
      optimized_forklift_m: number;
      deadhead_meters_saved: number;
      deadhead_saved_pct: number;
      aisle_conflicts: number;
      aisle_wait_minutes: number;
      total_schedule_windows: number;
      unbatched_door_openings: number;
      batched_door_openings: number;
      door_openings_saved: number;
      door_reduction_pct: number;
      thermal_open_minutes_saved: number;
    };
    forklift_loops: ScheduledTrip[];
    picker_routes: ScheduledTrip[];
    cooler_batches: CoolerBatch[];
  };
  hygiene_summary: {
    filename: string;
    total_rows: number;
    valid_rows: number;
    quarantined_skus: string[];
    missing_scan_count: number;
    duplicate_bin_count: number;
    missing_expiry_count: number;
    overall_scan_noise_rate: number;
    issues: Array<{
      row_index: number;
      sku_id: string;
      sku_name: string;
      issue_type: string;
      severity: string;
      detail: string;
    }>;
  } | null;
}

export function formatMoney(usd: number, currency: CurrencyMode, usdToLkr = 300): string {
  if (currency === 'LKR') {
    const lkr = usd * usdToLkr;
    if (Math.abs(lkr) >= 1_000_000) {
      return `Rs. ${(lkr / 1_000_000).toFixed(2)}M`;
    }
    return `Rs. ${Math.round(lkr).toLocaleString()}`;
  }
  return `$${usd.toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`;
}

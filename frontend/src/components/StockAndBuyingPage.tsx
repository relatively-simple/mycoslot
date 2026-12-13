import React, { useState } from 'react';
import {
  AlertTriangle,
  Download,
  FileSpreadsheet,
  Flame,
  PackageCheck,
  ShoppingCart,
  Smartphone,
  Snowflake,
  Sparkles,
  TrendingDown,
  TrendingUp,
  Upload,
} from 'lucide-react';
import { CurrencyMode, WarehousePlanResponse, formatMoney } from '../types';

interface Props {
  plan: WarehousePlanResponse;
  currency: CurrencyMode;
  locationId: string;
  weatherProfile: string;
  festivalPromo: boolean;
  activeSignalIds?: string[] | null;
  operationalNote?: string;
  onUploadCsv: (e: React.ChangeEvent<HTMLInputElement>) => void;
  onLoadAnnualFlow: () => void;
  onOpenPhoneModal: () => void;
}

export const StockAndBuyingPage: React.FC<Props> = ({
  plan,
  currency,
  locationId,
  weatherProfile,
  festivalPromo,
  activeSignalIds,
  operationalNote,
  onUploadCsv,
  onLoadAnnualFlow,
  onOpenPhoneModal,
}) => {
  const [purchaseFilter, setPurchaseFilter] = useState<'ALL' | 'BUY_NOW' | 'REDUCE_INTAKE' | 'CHILLED'>('ALL');
  const ai = plan.ai_surroundings;
  const adjustments = ai?.intake_adjustments || [];
  const boostList = adjustments.filter((a) => a.action === 'INCREASE_ORDER');
  const cutList = adjustments.filter((a) => a.action === 'REDUCE_INTAKE');

  const purchasePlan = plan.demand_purchase_plan || [];
  const filteredPurchasePlan = purchasePlan.filter((item) => {
    if (purchaseFilter === 'BUY_NOW') return item.action === 'BUY_NOW';
    if (purchaseFilter === 'REDUCE_INTAKE') return item.action === 'REDUCE_INTAKE';
    if (purchaseFilter === 'CHILLED') return item.temp_zone === 'CHILLED';
    return true;
  });

  const buyCount = purchasePlan.filter((i) => i.action === 'BUY_NOW').length;
  const cutCount = purchasePlan.filter((i) => i.action === 'REDUCE_INTAKE').length;
  const chilledCount = purchasePlan.filter((i) => i.temp_zone === 'CHILLED').length;
  const totalBoxesToOrder = filteredPurchasePlan.reduce((sum, i) => sum + i.recommended_boxes_to_buy, 0);
  const totalOrderCostUsd = filteredPurchasePlan.reduce((sum, i) => sum + i.estimated_cost_usd, 0);

  const poParams = new URLSearchParams({
    location_id: locationId,
    weather_profile: weatherProfile,
    festival_promo_active: String(festivalPromo),
    operational_note: operationalNote || '',
  });
  if (activeSignalIds) {
    poParams.set('active_signal_ids', activeSignalIds.join(','));
  }
  const exportPoUrl = `/api/purchase-plan/export?${poParams.toString()}`;

  return (
    <div className="space-y-5">
      {/* Top Action Strip + AI Executive Summary */}
      <div className="rounded-xl border border-zinc-200/90 dark:border-zinc-800 bg-white dark:bg-zinc-900 shadow-sm dark:shadow-none p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1 max-w-2xl">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-emerald-600 dark:text-emerald-400">
            <Sparkles className="h-3.5 w-3.5" />
            {ai?.mode_label || 'Surroundings & Selling-Stats Stock Engine'}
          </div>
          <p className="text-xs text-zinc-600 dark:text-zinc-300">
            {ai?.executive_brief || 'Live stock counts and AI weather/news trends adjust your buying orders automatically.'}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onOpenPhoneModal}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-300 dark:border-zinc-700 px-3 py-1.5 text-xs font-medium text-zinc-700 dark:text-zinc-200 hover:bg-zinc-100 dark:hover:bg-zinc-800"
          >
            <Smartphone className="h-3.5 w-3.5 text-emerald-500" />
            Phone Scanner &amp; QRs
          </button>
          <label className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 cursor-pointer">
            <Upload className="h-3.5 w-3.5" />
            Upload Flow / Stock CSV
            <input type="file" accept=".csv" onChange={onUploadCsv} className="hidden" />
          </label>
          <button
            type="button"
            onClick={onLoadAnnualFlow}
            className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-1.5 text-xs font-semibold text-emerald-700 dark:text-emerald-300 hover:bg-emerald-500/20"
          >
            <FileSpreadsheet className="h-3.5 w-3.5" />
            Load 365d Flow
          </button>
          <a
            href="/api/samples/annual-flow-csv"
            download="sri_lanka_annual_warehouse_flow_2025.csv"
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-300 dark:border-zinc-700 px-3 py-1.5 text-xs font-medium text-zinc-600 dark:text-zinc-300 hover:bg-zinc-100 dark:hover:bg-zinc-800"
          >
            <Download className="h-3.5 w-3.5" />
            365d CSV
          </a>
        </div>
      </div>

      {/* Annual Flow Analysis Banner */}
      {plan.flow_analysis_summary && (
        <div className="rounded-xl border border-emerald-300/60 dark:border-emerald-500/30 bg-emerald-50/70 dark:bg-emerald-950/25 px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-emerald-900 dark:text-emerald-200">
          <div className="flex items-center gap-2 font-medium">
            <PackageCheck className="h-4 w-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
            <span>
              <strong>Annual Stock Flow Analyzed:</strong> {plan.flow_analysis_summary.days_analyzed} days ({plan.flow_analysis_summary.date_range}) &bull;{' '}
              {plan.flow_analysis_summary.total_rows.toLocaleString()} daily flow rows &bull;{' '}
              {plan.flow_analysis_summary.unique_skus} products across {plan.flow_analysis_summary.categories_covered} categories
            </span>
          </div>
          <span className="font-mono text-[11px] text-emerald-700 dark:text-emerald-300">
            {plan.flow_analysis_summary.total_annual_units_sold.toLocaleString()} units sold/yr
          </span>
        </div>
      )}

      {/* Bidirectional Weather & News Purchasing Adjustments (Order More vs Reduce Intake) */}
      {(boostList.length > 0 || cutList.length > 0) && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="rounded-xl border border-emerald-200 dark:border-emerald-800/60 bg-emerald-50/50 dark:bg-emerald-950/20 p-4 space-y-2.5">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-emerald-700 dark:text-emerald-300">
              <TrendingUp className="h-4 w-4" />
              Increase Stock Order ({boostList.length})
            </div>
            {boostList.length === 0 ? (
              <p className="text-xs text-zinc-500 dark:text-zinc-400">No seasonal surge categories flagged right now.</p>
            ) : (
              boostList.map((a) => (
                <div key={a.family} className="rounded-lg bg-white/80 dark:bg-zinc-900/80 border border-emerald-500/20 p-2.5 text-xs">
                  <div className="flex items-center justify-between font-semibold text-zinc-900 dark:text-zinc-100">
                    <span>{a.label}</span>
                    <span className="font-mono text-emerald-600 dark:text-emerald-400">+{Math.abs(a.delta_pct)}%</span>
                  </div>
                  <p className="text-[11px] text-zinc-600 dark:text-zinc-400 mt-0.5">{a.reason}</p>
                </div>
              ))
            )}
          </div>

          <div className="rounded-xl border border-amber-200 dark:border-amber-800/60 bg-amber-50/50 dark:bg-amber-950/20 p-4 space-y-2.5">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-amber-700 dark:text-amber-300">
              <TrendingDown className="h-4 w-4" />
              Reduce Intake / Slow Buying ({cutList.length})
            </div>
            {cutList.length === 0 ? (
              <p className="text-xs text-zinc-500 dark:text-zinc-400">No weather-driven intake reductions triggered.</p>
            ) : (
              cutList.map((a) => (
                <div key={a.family} className="rounded-lg bg-white/80 dark:bg-zinc-900/80 border border-amber-500/20 p-2.5 text-xs">
                  <div className="flex items-center justify-between font-semibold text-zinc-900 dark:text-zinc-100">
                    <span>{a.label}</span>
                    <span className="font-mono text-amber-600 dark:text-amber-400">{a.delta_pct}%</span>
                  </div>
                  <p className="text-[11px] text-zinc-600 dark:text-zinc-400 mt-0.5">{a.reason}</p>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* Dedicated Demand-Based Purchasing Plan (Exact Boxes & Cases to Buy) */}
      <div className="rounded-xl border border-zinc-200/90 dark:border-zinc-800 bg-white dark:bg-zinc-900 shadow-sm dark:shadow-none p-5 space-y-3.5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-800 dark:text-zinc-100 flex items-center gap-2">
              <ShoppingCart className="h-4 w-4 text-emerald-500" />
              Demand-Based Purchasing Plan (Boxes &amp; Cases)
            </h3>
            <p className="text-xs text-zinc-500 dark:text-zinc-400 mt-0.5">
              Exact boxes and units to purchase for the next 14 days (lead time + safety buffer) across 20 warehouse categories.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-0.5 text-[11px] font-medium">
              <button
                type="button"
                onClick={() => setPurchaseFilter('ALL')}
                className={`rounded-md px-2.5 py-1 transition ${
                  purchaseFilter === 'ALL'
                    ? 'bg-emerald-600 text-white'
                    : 'text-zinc-600 dark:text-zinc-400 hover:text-zinc-900 dark:hover:text-zinc-200'
                }`}
              >
                All ({purchasePlan.length})
              </button>
              <button
                type="button"
                onClick={() => setPurchaseFilter('BUY_NOW')}
                className={`rounded-md px-2.5 py-1 transition ${
                  purchaseFilter === 'BUY_NOW'
                    ? 'bg-emerald-600 text-white'
                    : 'text-zinc-600 dark:text-zinc-400 hover:text-zinc-900 dark:hover:text-zinc-200'
                }`}
              >
                Buy Now ({buyCount})
              </button>
              <button
                type="button"
                onClick={() => setPurchaseFilter('REDUCE_INTAKE')}
                className={`rounded-md px-2.5 py-1 transition ${
                  purchaseFilter === 'REDUCE_INTAKE'
                    ? 'bg-amber-600 text-white'
                    : 'text-zinc-600 dark:text-zinc-400 hover:text-zinc-900 dark:hover:text-zinc-200'
                }`}
              >
                Reduce Intake ({cutCount})
              </button>
              <button
                type="button"
                onClick={() => setPurchaseFilter('CHILLED')}
                className={`rounded-md px-2.5 py-1 transition ${
                  purchaseFilter === 'CHILLED'
                    ? 'bg-sky-600 text-white'
                    : 'text-zinc-600 dark:text-zinc-400 hover:text-zinc-900 dark:hover:text-zinc-200'
                }`}
              >
                Chilled ({chilledCount})
              </button>
            </div>
            <a
              href={exportPoUrl}
              download="mycoslot_purchase_order.csv"
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500"
            >
              <Download className="h-3.5 w-3.5" />
              Export PO (.csv)
            </a>
          </div>
        </div>

        {/* Summary Strip */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 px-3.5 py-2 text-xs">
          <div className="text-zinc-600 dark:text-zinc-400">
            Showing <strong className="text-zinc-900 dark:text-zinc-100">{filteredPurchasePlan.length}</strong> priority products across active categories
          </div>
          <div className="flex items-center gap-4 font-mono">
            <span className="text-emerald-700 dark:text-emerald-400 font-semibold">
              Order Total: {totalBoxesToOrder.toLocaleString()} boxes
            </span>
            <span className="text-zinc-700 dark:text-zinc-300 font-semibold">
              Est. Cost: {formatMoney(totalOrderCostUsd, currency, plan.parameters.usd_to_lkr)}
            </span>
          </div>
        </div>

        <div className="overflow-x-auto rounded-lg border border-zinc-200 dark:border-zinc-800">
          <table className="w-full text-left text-xs">
            <thead className="bg-zinc-50 dark:bg-zinc-950 text-zinc-500 dark:text-zinc-400 border-b border-zinc-200 dark:border-zinc-800">
              <tr>
                <th className="px-3 py-2">Product &amp; Category</th>
                <th className="px-3 py-2">Current Stock</th>
                <th className="px-3 py-2">14d Predicted Need</th>
                <th className="px-3 py-2">Recommended Order</th>
                <th className="px-3 py-2">Est. Cost</th>
                <th className="px-3 py-2">Driver</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-200 dark:divide-zinc-800">
              {filteredPurchasePlan.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-6 text-center text-zinc-500 dark:text-zinc-400">
                    No products match this filter under the current weather scenario.
                  </td>
                </tr>
              ) : (
                filteredPurchasePlan.map((item) => (
                  <tr key={item.sku_id} className="hover:bg-zinc-50 dark:hover:bg-zinc-800/40">
                    <td className="px-3 py-2">
                      <div className="font-semibold text-zinc-900 dark:text-zinc-100 flex items-center gap-1.5">
                        <span>{item.sku_name}</span>
                        {item.temp_zone === 'CHILLED' && (
                          <span className="inline-flex items-center gap-0.5 rounded bg-sky-500/15 px-1.5 py-0.5 text-[9px] font-bold text-sky-600 dark:text-sky-400">
                            <Snowflake className="h-2.5 w-2.5" /> CHILLED
                          </span>
                        )}
                      </div>
                      <div className="text-[10px] font-mono text-zinc-500">
                        {item.category_label} &bull; {item.units_per_box} u/box
                      </div>
                    </td>
                    <td className="px-3 py-2 font-mono text-zinc-700 dark:text-zinc-300 whitespace-nowrap">
                      <div className="font-semibold text-zinc-900 dark:text-zinc-100">{item.current_stock_boxes} boxes</div>
                      <div className="text-[10px] text-zinc-500">{item.current_stock_units.toLocaleString()} units</div>
                    </td>
                    <td className="px-3 py-2 font-mono text-zinc-700 dark:text-zinc-300 whitespace-nowrap">
                      <div className="font-semibold">{item.predicted_14d_boxes} boxes</div>
                      <div className="text-[10px] text-zinc-500">{item.predicted_14d_units.toLocaleString()} units ({item.daily_sales_rate}/d)</div>
                    </td>
                    <td className="px-3 py-2 font-mono whitespace-nowrap">
                      {item.action === 'BUY_NOW' ? (
                        <div className="inline-flex flex-col rounded-md bg-emerald-500/15 px-2 py-1 text-emerald-700 dark:text-emerald-300">
                          <span className="font-bold">Buy {item.recommended_boxes_to_buy} boxes</span>
                          <span className="text-[10px] opacity-85">({item.recommended_units_to_buy.toLocaleString()} units)</span>
                        </div>
                      ) : item.action === 'REDUCE_INTAKE' ? (
                        <div className="inline-flex flex-col rounded-md bg-amber-500/15 px-2 py-1 text-amber-700 dark:text-amber-300">
                          <span className="font-bold">Cut Intake ({item.surge_delta_pct}%)</span>
                          <span className="text-[10px] opacity-85">0 boxes — hold buying</span>
                        </div>
                      ) : (
                        <span className="inline-flex rounded-md bg-zinc-100 dark:bg-zinc-800 px-2 py-1 text-[11px] font-semibold text-zinc-600 dark:text-zinc-300">
                          Hold / Stock OK
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 font-mono text-zinc-700 dark:text-zinc-300 whitespace-nowrap">
                      {item.estimated_cost_usd > 0
                        ? formatMoney(item.estimated_cost_usd, currency, plan.parameters.usd_to_lkr)
                        : '—'}
                    </td>
                    <td className="px-3 py-2 text-[11px] text-zinc-600 dark:text-zinc-400 max-w-[230px]">
                      {item.driver_reason}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Live Fast-Selling Products & Expected Stock to Buy */}
      <div className="rounded-xl border border-zinc-200/90 dark:border-zinc-800 bg-white dark:bg-zinc-900 shadow-sm dark:shadow-none p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-700 dark:text-zinc-200 flex items-center gap-2">
              <Flame className="h-4 w-4 text-amber-500" />
              Fast-Selling Products &amp; Live Floor Velocity
            </h3>
            <p className="text-xs text-zinc-500 dark:text-zinc-400 mt-0.5">
              Ranked by live phone QR scans + AI selling velocity across {plan.summary_kpis.total_skus_monitored.toLocaleString()} products.
            </p>
          </div>
          <span className="font-mono text-[11px] text-emerald-600 dark:text-emerald-400">
            Floor Scans Logged: {plan.summary_kpis.total_scans_logged}
          </span>
        </div>

        {plan.forecast_mode_notice?.warning && (
          <div className="mb-3 rounded-lg border border-amber-300/60 dark:border-amber-500/30 bg-amber-50/70 dark:bg-amber-950/30 px-3 py-2 text-xs text-amber-900 dark:text-amber-200 flex items-start gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-amber-500" />
            <span>{plan.forecast_mode_notice.warning}</span>
          </div>
        )}

        <div className="overflow-x-auto rounded-lg border border-zinc-200 dark:border-zinc-800">
          <table className="w-full text-left text-xs">
            <thead className="bg-zinc-50 dark:bg-zinc-950 text-zinc-500 dark:text-zinc-400 border-b border-zinc-200 dark:border-zinc-800">
              <tr>
                <th className="px-3 py-2">Tier</th>
                <th className="px-3 py-2">Product</th>
                <th className="px-3 py-2">Live Stock</th>
                <th className="px-3 py-2">Today Out / In</th>
                <th className="px-3 py-2">Sales Speed</th>
                <th className="px-3 py-2">Cover</th>
                <th className="px-3 py-2">Expected Stock to Buy</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-200 dark:divide-zinc-800">
              {plan.fast_selling_products.slice(0, 10).map((p) => (
                <tr key={p.sku_id} className="hover:bg-zinc-50 dark:hover:bg-zinc-800/40">
                  <td className="px-3 py-2">
                    <span className="inline-flex h-5 w-5 items-center justify-center rounded font-mono text-[11px] font-bold bg-emerald-500/15 text-emerald-600 dark:text-emerald-400">
                      {p.abc_class || 'A'}
                    </span>
                  </td>
                  <td className="px-3 py-2 font-medium text-zinc-900 dark:text-zinc-100">
                    {p.sku_name}
                    <div className="text-[10px] font-mono text-zinc-500 flex items-center gap-1.5">
                      <span>{p.sku_id} &bull; {p.family}</span>
                      {p.forecast_method === 'ALGORITHMIC_EWMA' && (
                        <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[9px] font-bold text-amber-600 dark:text-amber-400">
                          EWMA
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="px-3 py-2 font-mono font-bold text-zinc-900 dark:text-zinc-100">
                    {p.live_stock_qty} u
                  </td>
                  <td className="px-3 py-2 font-mono text-[11px]">
                    <span className="text-amber-600 dark:text-amber-400">-{p.scanned_out_today}</span>
                    {' / '}
                    <span className="text-emerald-600 dark:text-emerald-400">+{p.scanned_in_today}</span>
                  </td>
                  <td className="px-3 py-2 font-mono text-zinc-700 dark:text-zinc-300">
                    {p.ai_daily_velocity} u/d
                  </td>
                  <td className="px-3 py-2 font-mono">
                    <span className={p.days_of_cover <= 5 ? 'text-rose-500 font-bold' : 'text-zinc-600 dark:text-zinc-400'}>
                      {p.days_of_cover}d
                    </span>
                  </td>
                  <td className="px-3 py-2 font-mono font-bold">
                    {p.expected_stock_to_buy > 0 ? (
                      <span className="text-amber-600 dark:text-amber-400">Buy +{p.expected_stock_to_buy} u</span>
                    ) : (
                      <span className="text-emerald-600 dark:text-emerald-400">Sufficient</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Supplier Purchase Orders & Perishable FEFO Rescue */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-zinc-200/90 dark:border-zinc-800 bg-white dark:bg-zinc-900 shadow-sm dark:shadow-none p-4 space-y-2.5">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-zinc-700 dark:text-zinc-200">
            <ShoppingCart className="h-4 w-4 text-emerald-500" />
            Supplier Restock Orders ({plan.stocking_and_fefo.supplier_po_alerts.length})
          </div>
          {plan.stocking_and_fefo.supplier_po_alerts.slice(0, 6).map((po) => (
            <div key={po.sku_id} className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-2.5 text-xs flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="font-semibold text-zinc-900 dark:text-zinc-100 truncate">{po.sku_name}</div>
                <div className="text-[11px] text-zinc-500 dark:text-zinc-400 truncate">{po.weather_driver}</div>
              </div>
              <div className="text-right shrink-0 font-mono">
                <div className="font-bold text-emerald-600 dark:text-emerald-400">+{po.recommended_po_units} u</div>
                <div className="text-[10px] text-zinc-500">
                  {formatMoney(po.estimated_order_cost_usd, currency, plan.parameters.usd_to_lkr)}
                </div>
              </div>
            </div>
          ))}
        </div>

        <div className="rounded-xl border border-zinc-200/90 dark:border-zinc-800 bg-white dark:bg-zinc-900 shadow-sm dark:shadow-none p-4 space-y-2.5">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-zinc-700 dark:text-zinc-200">
            <Snowflake className="h-4 w-4 text-sky-500" />
            Expiring Stock Dispatch First ({plan.stocking_and_fefo.fefo_rescue_alerts.length})
          </div>
          {plan.stocking_and_fefo.fefo_rescue_alerts.slice(0, 6).map((al) => (
            <div key={al.sku_id} className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-2.5 text-xs flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="font-semibold text-zinc-900 dark:text-zinc-100 truncate">{al.sku_name}</div>
                <div className="text-[11px] text-zinc-500 dark:text-zinc-400 truncate">{al.recommended_action}</div>
              </div>
              <span className="rounded px-2 py-0.5 text-[10px] font-bold bg-rose-500/15 text-rose-500 shrink-0">
                {al.days_to_expiry}d left
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};

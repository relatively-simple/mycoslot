import React from 'react';
import {
  AlertTriangle,
  Flame,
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
  onUploadCsv: (e: React.ChangeEvent<HTMLInputElement>) => void;
  onLoadSample: (name: string) => void;
  onOpenPhoneModal: () => void;
}

export const StockAndBuyingPage: React.FC<Props> = ({
  plan,
  currency,
  onUploadCsv,
  onLoadSample,
  onOpenPhoneModal,
}) => {
  const ai = plan.ai_surroundings;
  const adjustments = ai?.intake_adjustments || [];
  const boostList = adjustments.filter((a) => a.action === 'INCREASE_ORDER');
  const cutList = adjustments.filter((a) => a.action === 'REDUCE_INTAKE');

  return (
    <div className="space-y-5">
      {/* Top Action Strip + AI Executive Summary */}
      <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 flex flex-wrap items-center justify-between gap-3">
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
            Upload Stock
            <input type="file" accept=".csv" onChange={onUploadCsv} className="hidden" />
          </label>
          <button
            type="button"
            onClick={() => onLoadSample('messy_colombo_upload.csv')}
            className="rounded-lg border border-zinc-300 dark:border-zinc-700 px-3 py-1.5 text-xs font-medium text-zinc-600 dark:text-zinc-300 hover:bg-zinc-100 dark:hover:bg-zinc-800"
          >
            Sample Stock
          </button>
        </div>
      </div>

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

      {/* Live Fast-Selling Products & Expected Stock to Buy */}
      <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-700 dark:text-zinc-200 flex items-center gap-2">
              <Flame className="h-4 w-4 text-amber-500" />
              Fast-Selling Products &amp; Expected Stock to Buy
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
                      <span>{p.sku_id} • {p.family}</span>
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
        <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 space-y-2.5">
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

        <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 space-y-2.5">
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

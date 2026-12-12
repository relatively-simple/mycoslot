import React from 'react';
import { Calendar, CloudRain, Newspaper, RefreshCw, ShieldCheck } from 'lucide-react';
import { WarehousePlanResponse } from '../types';

interface Props {
  plan: WarehousePlanResponse;
  weatherProfile: string;
  activeSignalIds: string[];
  festivalPromo: boolean;
  operationalNote: string;
  maxRearrangements: number;
  loading: boolean;
  refreshingNews: boolean;
  onChangeProfile: (profile: string) => void;
  onToggleSignal: (signalId: string) => void;
  onRefreshNews: () => void;
  onToggleFestival: (val: boolean) => void;
  onChangeNote: (val: string) => void;
  onChangeMaxMoves: (val: number) => void;
  onOptimize: () => void;
}

const PROFILE_OPTIONS = [
  { id: 'live', label: 'Live 14d Forecast' },
  { id: 'rain_today_only', label: 'Rained Today Only' },
  { id: 'approaching_monsoon', label: 'Approaching Season' },
  { id: 'sustained_heatwave', label: 'Sustained Heatwave' },
  { id: 'cool_wet_slowdown', label: 'Cool Damp Drop' },
];

export const DataAndWeatherPanel: React.FC<Props> = ({
  plan,
  weatherProfile,
  activeSignalIds,
  festivalPromo,
  operationalNote,
  maxRearrangements,
  loading,
  refreshingNews,
  onChangeProfile,
  onToggleSignal,
  onRefreshNews,
  onToggleFestival,
  onChangeNote,
  onChangeMaxMoves,
  onOptimize,
}) => {
  const wx = plan.weather;
  const hz = wx.horizon_analysis;
  const maxRain = Math.max(30, ...wx.daily_forecast.map((d) => d.precip_mm));

  const isTransient = hz.regime_label === 'TRANSIENT_1DAY_RAIN';
  const isProactive = hz.regime_label === 'APPROACHING_WET_SEASON' || hz.regime_label === 'SUSTAINED_MONSOON';

  return (
    <section className="no-print grid grid-cols-1 gap-4 lg:grid-cols-12">
      {/* Left: 14-Day Weather Horizon & Persistence Gate */}
      <div className="lg:col-span-6 rounded-xl border border-zinc-200/90 dark:border-zinc-800 bg-white dark:bg-zinc-900 shadow-sm dark:shadow-none p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <CloudRain className="h-4 w-4 text-sky-500" />
            <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-700 dark:text-zinc-200">
              14-Day Weather Horizon &amp; Persistence Gate
            </h2>
          </div>
          <span className="text-[11px] font-mono text-zinc-500 dark:text-zinc-400">
            Today: {hz.today_rain_mm}mm • D+1..13: {hz.forward_wet_days_count} wet days
          </span>
        </div>

        {/* Profile Selector Pills */}
        <div className="flex flex-wrap gap-1.5">
          {PROFILE_OPTIONS.map((opt) => {
            const active = weatherProfile === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                onClick={() => onChangeProfile(opt.id)}
                className={`rounded-md px-2.5 py-1 text-[11px] font-medium border transition ${
                  active
                    ? 'bg-emerald-600 text-white border-emerald-600'
                    : 'bg-zinc-50 dark:bg-zinc-950 text-zinc-700 dark:text-zinc-300 border-zinc-200 dark:border-zinc-800 hover:border-zinc-400 dark:hover:border-zinc-700'
                }`}
              >
                {opt.label}
              </button>
            );
          })}
        </div>

        {/* 14-Day Bar Sparkline: Today (D0) vs Forward Horizon (D+1..D+13) */}
        <div className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-3">
          <div className="flex items-end gap-1.5 h-16">
            {wx.daily_forecast.slice(0, 14).map((d, idx) => {
              const pct = Math.max(8, Math.round((d.precip_mm / maxRain) * 100));
              const isToday = idx === 0;
              const isWet = d.precip_mm >= 18;
              return (
                <div key={d.date} className="flex-1 flex flex-col items-center gap-1 h-full justify-end group">
                  <div
                    title={`${d.date}: ${d.precip_mm}mm, ${d.temp_max_c}°C`}
                    style={{ height: `${pct}%` }}
                    className={`w-full rounded-t transition-all ${
                      isToday
                        ? 'bg-amber-500'
                        : isWet
                          ? 'bg-sky-500'
                          : 'bg-zinc-300 dark:bg-zinc-700'
                    }`}
                  />
                </div>
              );
            })}
          </div>
          <div className="mt-1.5 flex items-center justify-between text-[10px] font-mono text-zinc-500 dark:text-zinc-400">
            <span className="text-amber-600 dark:text-amber-400 font-semibold">D0 Today</span>
            <span>Forward Horizon (Days +1 to +13 — Drives Bay Relocation)</span>
          </div>
        </div>

        {/* Persistence Verdict */}
        <div
          className={`rounded-lg border px-3 py-2 text-xs flex items-start gap-2 ${
            isTransient
              ? 'border-amber-300/60 dark:border-amber-500/30 bg-amber-50/70 dark:bg-amber-950/30 text-amber-900 dark:text-amber-200'
              : isProactive
                ? 'border-emerald-300/60 dark:border-emerald-500/30 bg-emerald-50/70 dark:bg-emerald-950/30 text-emerald-900 dark:text-emerald-200'
                : 'border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 text-zinc-600 dark:text-zinc-300'
          }`}
        >
          <ShieldCheck className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{hz.persistence_explanation}</span>
        </div>
      </div>

      {/* Right: Live Local News RSS & Operational Factors */}
      <div className="lg:col-span-6 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 flex flex-col justify-between space-y-3">
        <div className="space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Newspaper className="h-4 w-4 text-emerald-500" />
              <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-700 dark:text-zinc-200">
                Live Local News RSS &amp; Operational Factors
              </h2>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-[10px] font-mono text-zinc-500 dark:text-zinc-400">
                {plan.news_feed.feed_source}
              </span>
              <button
                type="button"
                onClick={onRefreshNews}
                disabled={refreshingNews}
                className="inline-flex items-center gap-1 rounded border border-zinc-200 dark:border-zinc-700 px-2 py-0.5 text-[11px] font-medium text-zinc-600 dark:text-zinc-300 hover:bg-zinc-100 dark:hover:bg-zinc-800"
              >
                <RefreshCw className={`h-3 w-3 ${refreshingNews ? 'animate-spin' : ''}`} />
                Refresh
              </button>
            </div>
          </div>

          <div className="space-y-1.5 max-h-[146px] overflow-y-auto pr-1">
            {plan.news_feed.signals.map((sig) => {
              const isOn = activeSignalIds.includes(sig.signal_id);
              return (
                <label
                  key={sig.signal_id}
                  className={`flex items-start gap-2.5 rounded-lg border p-2 text-xs cursor-pointer transition ${
                    isOn
                      ? 'border-emerald-600/50 bg-emerald-50/60 dark:bg-emerald-950/25'
                      : 'border-zinc-200 dark:border-zinc-800 bg-zinc-50/50 dark:bg-zinc-950/60 opacity-75 hover:opacity-100'
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={isOn}
                    onChange={() => onToggleSignal(sig.signal_id)}
                    className="mt-0.5 rounded accent-emerald-600"
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-zinc-900 dark:text-zinc-100 text-[11px]">
                        {sig.factor_label} ({sig.persists_days}d window)
                      </span>
                      <span className="text-[10px] font-mono text-zinc-500 dark:text-zinc-400 shrink-0">
                        {sig.source}
                      </span>
                    </div>
                    <p className="text-[11px] text-zinc-600 dark:text-zinc-400 truncate">{sig.headline}</p>
                  </div>
                </label>
              );
            })}
          </div>
        </div>

        {/* Manual Note + Holiday + Move Cap */}
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-12 pt-2 border-t border-zinc-200 dark:border-zinc-800 items-center">
          <input
            id="operational-note-input"
            name="operational_note"
            type="text"
            value={operationalNote}
            onChange={(e) => onChangeNote(e.target.value)}
            placeholder="Custom dispatch note (e.g. Supermarket promo, highway delay...)"
            className="sm:col-span-5 rounded-lg border border-zinc-300 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-900 dark:text-zinc-100 placeholder:text-zinc-400 focus:border-emerald-500 focus:outline-none"
          />
          <label className="sm:col-span-3 inline-flex items-center gap-1.5 text-xs font-medium text-zinc-700 dark:text-zinc-300 cursor-pointer">
            <input
              type="checkbox"
              checked={festivalPromo}
              onChange={(e) => onToggleFestival(e.target.checked)}
              className="rounded accent-emerald-600"
            />
            <Calendar className="h-3.5 w-3.5 text-amber-500" />
            Poya / Promo
          </label>
          <div className="sm:col-span-2 flex items-center gap-1.5 text-[11px] font-mono text-zinc-600 dark:text-zinc-400">
            <span>Cap:{maxRearrangements}</span>
            <input
              type="range"
              min={2}
              max={16}
              value={maxRearrangements}
              onChange={(e) => onChangeMaxMoves(Number(e.target.value))}
              className="w-full accent-emerald-600"
            />
          </div>
          <button
            type="button"
            onClick={onOptimize}
            disabled={loading}
            className="sm:col-span-2 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 transition disabled:opacity-60"
          >
            {loading ? 'Running...' : 'Re-Run'}
          </button>
        </div>
      </div>
    </section>
  );
};

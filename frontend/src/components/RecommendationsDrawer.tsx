import React, { useState } from 'react';
import { Bell, Check, TrendingDown, TrendingUp, Truck, AlertTriangle, X } from 'lucide-react';
import { RecommendationItem } from '../types';

interface Props {
  open: boolean;
  recommendations: RecommendationItem[];
  onClose: () => void;
  onApply: (id: number) => Promise<void>;
  onDismiss: (id: number) => Promise<void>;
}

export const RecommendationsDrawer: React.FC<Props> = ({
  open,
  recommendations,
  onClose,
  onApply,
  onDismiss,
}) => {
  const [busyId, setBusyId] = useState<number | null>(null);

  if (!open) return null;

  const pending = recommendations.filter((r) => r.status === 'PENDING');
  const resolved = recommendations.filter((r) => r.status !== 'PENDING');

  async function handleAction(id: number, kind: 'apply' | 'dismiss') {
    setBusyId(id);
    try {
      if (kind === 'apply') await onApply(id);
      else await onDismiss(id);
    } finally {
      setBusyId(null);
    }
  }

  function renderIcon(type: RecommendationItem['rec_type']) {
    if (type === 'REDUCE_INTAKE') return <TrendingDown className="h-4 w-4 text-amber-400 shrink-0" />;
    if (type === 'INCREASE_ORDER') return <TrendingUp className="h-4 w-4 text-emerald-400 shrink-0" />;
    if (type === 'SHELF_BLOCKED') return <AlertTriangle className="h-4 w-4 text-rose-400 shrink-0" />;
    return <Truck className="h-4 w-4 text-cyan-400 shrink-0" />;
  }

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-sm">
      <div className="w-full max-w-md h-full bg-white dark:bg-zinc-950 border-l border-zinc-200 dark:border-zinc-800 shadow-2xl flex flex-col">
        <div className="flex items-center justify-between px-5 py-4 border-b border-zinc-200 dark:border-zinc-800">
          <div className="flex items-center gap-2">
            <Bell className="h-4 w-4 text-emerald-500" />
            <h3 className="text-sm font-bold text-zinc-900 dark:text-zinc-100">
              Smart Usage &amp; AI Alerts
            </h3>
            {pending.length > 0 && (
              <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-bold text-emerald-600 dark:text-emerald-400">
                {pending.length} new
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          {pending.length === 0 ? (
            <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-900 p-5 text-center text-xs text-zinc-500 dark:text-zinc-400">
              All usage &amp; weather recommendations are up to date. New floor scans or weather shifts will alert here.
            </div>
          ) : (
            pending.map((rec) => (
              <div
                key={rec.id}
                className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-900 p-3.5 space-y-2.5"
              >
                <div className="flex items-start gap-2.5">
                  {renderIcon(rec.rec_type)}
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-bold text-zinc-900 dark:text-zinc-100">
                      {rec.title}
                    </div>
                    <p className="text-xs text-zinc-600 dark:text-zinc-400 mt-0.5 leading-relaxed">
                      {rec.summary}
                    </p>
                  </div>
                </div>
                <div className="flex items-center justify-end gap-2">
                  <button
                    type="button"
                    disabled={busyId === rec.id}
                    onClick={() => handleAction(rec.id, 'dismiss')}
                    className="rounded-lg border border-zinc-300 dark:border-zinc-700 px-2.5 py-1 text-[11px] font-medium text-zinc-600 dark:text-zinc-300 hover:bg-zinc-200/50 dark:hover:bg-zinc-800"
                  >
                    Dismiss
                  </button>
                  <button
                    type="button"
                    disabled={busyId === rec.id}
                    onClick={() => handleAction(rec.id, 'apply')}
                    className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1 text-[11px] font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                  >
                    <Check className="h-3 w-3" />
                    Apply
                  </button>
                </div>
              </div>
            ))
          )}

          {resolved.length > 0 && (
            <div className="pt-3 border-t border-zinc-200 dark:border-zinc-800 space-y-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                Earlier Decisions
              </div>
              {resolved.slice(0, 6).map((rec) => (
                <div
                  key={rec.id}
                  className="rounded-lg border border-zinc-200/60 dark:border-zinc-800/60 px-3 py-2 text-xs flex items-center justify-between gap-2 opacity-70"
                >
                  <span className="truncate text-zinc-700 dark:text-zinc-300">{rec.title}</span>
                  <span className="font-mono text-[10px] uppercase text-zinc-500 shrink-0">
                    {rec.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

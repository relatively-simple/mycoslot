import React from 'react';
import { Clock, Navigation, Snowflake, Truck } from 'lucide-react';
import { ActiveTraceRoute, CoolerBatch, ScheduledTrip, WarehousePlanResponse } from '../types';

interface Props {
  plan: WarehousePlanResponse;
  activeTrace: ActiveTraceRoute | null;
  onTraceRoute: (route: ActiveTraceRoute | null) => void;
}

export const TripAndCoolerScheduleTab: React.FC<Props> = ({
  plan,
  activeTrace,
  onTraceRoute,
}) => {
  const tp = plan.trip_plan;

  function traceTrip(t: ScheduledTrip) {
    if (activeTrace?.id === t.trip_id) {
      onTraceRoute(null);
      return;
    }
    const isForklift = t.trip_id.startsWith('FL-');
    onTraceRoute({
      id: t.trip_id,
      title: `${t.trip_id} (${t.time_window})`,
      color: isForklift ? '#fbbf24' : '#a78bfa',
      waypoints: t.waypoints,
    });
  }

  function traceBatch(cb: CoolerBatch) {
    if (activeTrace?.id === cb.batch_id) {
      onTraceRoute(null);
      return;
    }
    onTraceRoute({
      id: cb.batch_id,
      title: `${cb.batch_id} (${cb.time_window})`,
      color: '#38bdf8',
      waypoints: cb.waypoints,
    });
  }

  return (
    <div className="space-y-5">
      {/* Cooler-Door Batching Schedule */}
      <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-700 dark:text-zinc-200 flex items-center gap-2">
              <Snowflake className="h-4 w-4 text-sky-500" />
              Batched Cooler-Door Schedule (Click to Trace Entry)
            </h3>
            <p className="text-xs text-zinc-500 dark:text-zinc-400 mt-0.5">
              Consolidates {tp.summary.unbatched_door_openings} individual chilled entries into{' '}
              <strong className="font-mono">{tp.summary.batched_door_openings}</strong> sealed Airlock batches—saving{' '}
              <strong className="font-mono">{tp.summary.door_openings_saved}</strong> door openings ({tp.summary.thermal_open_minutes_saved} min).
            </p>
          </div>
          <span className="font-mono text-xs font-bold text-sky-600 dark:text-sky-400">
            -{tp.summary.door_reduction_pct}% Door Openings
          </span>
        </div>

        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2 lg:grid-cols-4">
          {tp.cooler_batches.map((cb) => {
            const active = activeTrace?.id === cb.batch_id;
            return (
              <button
                key={cb.batch_id}
                onClick={() => traceBatch(cb)}
                className={`text-left rounded-lg border p-3 text-xs transition ${
                  active
                    ? 'border-sky-500 bg-sky-500/10'
                    : 'border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 hover:border-zinc-400 dark:hover:border-zinc-700'
                }`}
              >
                <div className="flex items-center justify-between font-mono font-bold text-zinc-900 dark:text-zinc-100">
                  <span>{cb.batch_id}</span>
                  <span className="text-sky-600 dark:text-sky-400">{cb.time_window}</span>
                </div>
                <div className="mt-1 text-zinc-700 dark:text-zinc-300">
                  {cb.order_lines_count} chilled lines • {cb.door_open_seconds}s pass
                </div>
                {cb.sample_items.length > 0 && (
                  <div className="mt-1 text-[11px] text-zinc-500 dark:text-zinc-400 truncate">
                    {cb.sample_items.join(', ')}
                  </div>
                )}
              </button>
            );
          })}
        </div>
      </div>

      {/* Conflict-Free Forklift & Picker Schedule */}
      <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4">
        <div className="mb-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-700 dark:text-zinc-200 flex items-center gap-2">
            <Clock className="h-4 w-4 text-emerald-500" />
            Conflict-Free Floor Schedule (Click Any Row to Trace Single Route)
          </h3>
          <p className="text-xs text-zinc-500 dark:text-zinc-400 mt-0.5">
            Forklift drops &amp; pickups are paired into dual-command loops ({tp.summary.deadhead_meters_saved} m deadhead saved) and locked to conflict-free aisle windows ({tp.summary.aisle_conflicts} conflicts, 0.0 min wait).
          </p>
        </div>

        <div className="overflow-x-auto rounded-lg border border-zinc-200 dark:border-zinc-800">
          <table className="w-full text-left text-xs">
            <thead className="bg-zinc-50 dark:bg-zinc-950 text-zinc-500 dark:text-zinc-400 border-b border-zinc-200 dark:border-zinc-800">
              <tr>
                <th className="px-3 py-2">Trip</th>
                <th className="px-3 py-2">Window</th>
                <th className="px-3 py-2">Type</th>
                <th className="px-3 py-2">Tasks</th>
                <th className="px-3 py-2">Aisles Locked</th>
                <th className="px-3 py-2">Distance / Saved</th>
                <th className="px-3 py-2">Wait</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-200 dark:divide-zinc-800">
              {[...tp.forklift_loops, ...tp.picker_routes].map((t) => {
                const isForklift = t.trip_id.startsWith('FL-');
                const active = activeTrace?.id === t.trip_id;
                return (
                  <tr
                    key={t.trip_id}
                    onClick={() => traceTrip(t)}
                    className={`cursor-pointer transition ${
                      active
                        ? 'bg-amber-500/10'
                        : 'hover:bg-zinc-50 dark:hover:bg-zinc-800/60'
                    }`}
                  >
                    <td className="px-3 py-2 font-mono font-bold text-zinc-900 dark:text-zinc-100 flex items-center gap-1.5">
                      {isForklift ? (
                        <Truck className="h-3.5 w-3.5 text-amber-500" />
                      ) : (
                        <Navigation className="h-3.5 w-3.5 text-violet-400" />
                      )}
                      {t.trip_id}
                    </td>
                    <td className="px-3 py-2 font-mono text-zinc-700 dark:text-zinc-300">{t.time_window}</td>
                    <td className="px-3 py-2 text-[11px] font-mono text-zinc-600 dark:text-zinc-400">
                      {t.trip_type.replace(/_/g, ' ')}
                    </td>
                    <td className="px-3 py-2 text-zinc-800 dark:text-zinc-200">{t.summary}</td>
                    <td className="px-3 py-2 font-mono text-zinc-600 dark:text-zinc-400">
                      {t.aisles_locked.length > 0 ? t.aisles_locked.map((a) => `A${a}`).join(', ') : 'Surge'}
                    </td>
                    <td className="px-3 py-2 font-mono text-zinc-700 dark:text-zinc-300">
                      {t.distance_m} m{' '}
                      {(t.saved_m ?? 0) > 0 && (
                        <span className="text-emerald-600 dark:text-emerald-400 font-bold">(-{t.saved_m} m)</span>
                      )}
                    </td>
                    <td className="px-3 py-2 font-mono font-bold text-emerald-600 dark:text-emerald-400">0.0m</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

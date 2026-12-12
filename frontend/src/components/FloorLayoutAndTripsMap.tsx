import React from 'react';
import { Layers, X } from 'lucide-react';
import { ActiveTraceRoute, WarehousePlanResponse } from '../types';

interface Props {
  plan: WarehousePlanResponse;
  activeTrace: ActiveTraceRoute | null;
  onClearTrace: () => void;
}

const CELL_FILL: Record<string, string> = {
  EMPTY: '#09090b',
  WALL: '#18181b',
  SHELF: '#1e293b',
  SURGE_SHELF: '#064e3b',
  COLD_STORAGE: '#0c4a6e',
  COOLER_DOOR: '#22d3ee',
  FORKLIFT_PATH: '#27272a',
  HUMAN_PATH: '#4c1d95',
  FORKLIFT_HOME: '#f59e0b',
  DOCK_IN: '#2563eb',
  DOCK_OUT: '#4f46e5',
};

export const FloorLayoutAndTripsMap: React.FC<Props> = ({
  plan,
  activeTrace,
  onClearTrace,
}) => {
  const { rows, cols, cell_size_m: cs, grid, surge_shelf_rcs, shelf_model } = plan.layout_grid;
  const surgeSet = new Set(surge_shelf_rcs.map(([r, c]) => `${r},${c}`));
  const occupied = plan.layout_plan.occupied_surge_bays;
  const shelfInfoMap = shelf_model?.shelves || {};
  const shelfSummary = shelf_model?.summary;

  return (
    <section className="rounded-xl border border-zinc-200/90 dark:border-zinc-800 bg-white dark:bg-zinc-900 shadow-sm dark:shadow-none p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Layers className="h-4 w-4 text-emerald-500" />
          <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-700 dark:text-zinc-200">
            {plan.layout_grid.name} ({cols * cs}m × {rows * cs}m)
          </h3>
          <span className="text-[11px] text-zinc-500 dark:text-zinc-400">
            • {occupied.length} Surge Bays
            {shelfSummary ? ` • ${shelfSummary.two_sided_count} 2-Sided / ${shelfSummary.one_sided_count} 1-Sided` : ''}
          </span>
        </div>

        <div className="flex items-center gap-2">
          {activeTrace ? (
            <button
              type="button"
              onClick={onClearTrace}
              className="inline-flex items-center gap-1.5 rounded-md border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[11px] font-medium text-amber-700 dark:text-amber-300 hover:bg-amber-500/20"
            >
              <span>Tracing: {activeTrace.title}</span>
              <X className="h-3.5 w-3.5" />
            </button>
          ) : (
            <span className="text-[11px] font-mono text-zinc-500 dark:text-zinc-400">
              Clean Floor View — click any move or trip row below to trace its A* path
            </span>
          )}
        </div>
      </div>

      {/* Painted Grid SVG Floorplan (ZERO travel lines by default) */}
      <div className="overflow-hidden rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-950 p-2.5">
        <svg viewBox={`0 0 ${cols * cs} ${rows * cs}`} className="w-full h-auto max-h-[320px] select-none">
          {grid.map((row, r) =>
            row.map((cell, c) => {
              const isSurge = cell === 'SHELF' && surgeSet.has(`${r},${c}`);
              const sInfo = cell === 'SHELF' ? shelfInfoMap[`${r},${c}`] : undefined;
              const isBlocked = sInfo?.access_mode === 'BLOCKED';
              const keyType = isSurge ? 'SURGE_SHELF' : cell;
              const x = c * cs;
              const y = r * cs;
              const openSides = sInfo?.open_sides || [];
              const accessColor = sInfo?.access_mode === 'TWO_SIDED' ? '#10b981' : '#38bdf8';
              return (
                <g key={`${r}-${c}`}>
                  <rect
                    x={x + 0.2}
                    y={y + 0.2}
                    width={cs - 0.4}
                    height={cs - 0.4}
                    rx={0.45}
                    fill={isBlocked ? '#78350f' : CELL_FILL[keyType] || '#18181b'}
                    stroke={isBlocked ? '#f59e0b' : isSurge ? '#10b981' : cell === 'WALL' ? '#3f3f46' : '#09090b'}
                    strokeWidth={isSurge || isBlocked ? 0.35 : 0.2}
                  />
                  {/* Open Shelf Side Indicators (N/S/E/W) */}
                  {cell === 'SHELF' && openSides.includes('N') && (
                    <line x1={x + 0.8} y1={y + 0.45} x2={x + cs - 0.8} y2={y + 0.45} stroke={accessColor} strokeWidth="0.4" />
                  )}
                  {cell === 'SHELF' && openSides.includes('S') && (
                    <line x1={x + 0.8} y1={y + cs - 0.45} x2={x + cs - 0.8} y2={y + cs - 0.45} stroke={accessColor} strokeWidth="0.4" />
                  )}
                  {cell === 'SHELF' && openSides.includes('W') && (
                    <line x1={x + 0.45} y1={y + 0.8} x2={x + 0.45} y2={y + cs - 0.8} stroke={accessColor} strokeWidth="0.4" />
                  )}
                  {cell === 'SHELF' && openSides.includes('E') && (
                    <line x1={x + cs - 0.45} y1={y + 0.8} x2={x + cs - 0.45} y2={y + cs - 0.8} stroke={accessColor} strokeWidth="0.4" />
                  )}
                  {cell === 'DOCK_IN' && (
                    <text x={x + cs / 2} y={y + cs / 2 + 0.7} textAnchor="middle" fill="#eff6ff" fontSize="1.6" fontWeight="bold">
                      IN
                    </text>
                  )}
                  {cell === 'DOCK_OUT' && (
                    <text x={x + cs / 2} y={y + cs / 2 + 0.7} textAnchor="middle" fill="#eef2ff" fontSize="1.5" fontWeight="bold">
                      OUT
                    </text>
                  )}
                  {cell === 'FORKLIFT_HOME' && (
                    <text x={x + cs / 2} y={y + cs / 2 + 0.7} textAnchor="middle" fill="#09090b" fontSize="1.6" fontWeight="bold">
                      FL
                    </text>
                  )}
                  {cell === 'COOLER_DOOR' && (
                    <text x={x + cs / 2} y={y + cs / 2 + 0.6} textAnchor="middle" fill="#09090b" fontSize="1.3" fontWeight="bold">
                      DR
                    </text>
                  )}
                </g>
              );
            })
          )}

          {/* Active Surge Bay Occupancy Dots */}
          {occupied.map((b) => {
            const fill =
              b.ergonomic_tier === 'HEAVY_BASE'
                ? '#38bdf8'
                : b.ergonomic_tier === 'FRAGILE_TOP'
                  ? '#fbbf24'
                  : '#10b981';
            return (
              <circle
                key={b.bay_id}
                cx={b.x}
                cy={b.y}
                r={1.1}
                fill={fill}
                stroke="#09090b"
                strokeWidth="0.3"
              >
                <title>{`${b.bay_id} (${b.ergonomic_tier}): ${b.sku_name}`}</title>
              </circle>
            );
          })}

          {/* Single Selected A* Route Trace ONLY */}
          {activeTrace && activeTrace.waypoints.length >= 2 && (
            <g>
              <polyline
                points={activeTrace.waypoints.map((w) => `${w.x},${w.y}`).join(' ')}
                fill="none"
                stroke={activeTrace.color}
                strokeWidth="1.05"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              {activeTrace.waypoints
                .filter((wp) => wp.label)
                .map((wp, idx) => (
                  <g key={idx}>
                    <circle
                      cx={wp.x}
                      cy={wp.y}
                      r={1.35}
                      fill={idx === 0 ? '#10b981' : activeTrace.color}
                      stroke="#09090b"
                      strokeWidth="0.3"
                    />
                    <text
                      x={wp.x}
                      y={wp.y - 1.9}
                      textAnchor="middle"
                      fill="#f4f4f5"
                      fontSize="1.75"
                      fontWeight="bold"
                    >
                      {wp.label}
                    </text>
                  </g>
                ))}
            </g>
          )}
        </svg>
      </div>

      {/* Compact Grid Legend */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-zinc-500 dark:text-zinc-400">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm bg-zinc-700" /> Forklift Path (Wide)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm bg-violet-900" /> Human Shortcut
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm bg-emerald-900 border border-emerald-500" /> Quick-Dispatch Surge Shelf
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm bg-sky-900" /> Cold Room + <span className="text-cyan-400 font-semibold">DR</span> Cooler Door
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm bg-amber-500" /> Forklift Home (FL)
        </span>
      </div>
    </section>
  );
};

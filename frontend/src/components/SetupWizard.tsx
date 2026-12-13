import React, { useEffect, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  Grid,
  KeyRound,
  Layers,
  MapPin,
  PackagePlus,
  Plus,
  Sparkles,
  Trash2,
  Upload,
  Warehouse,
  X,
  AlertTriangle,
} from 'lucide-react';
import {
  AISurroundingsBrief,
  LayoutTemplate,
  ShelfCellModel,
  ShelfModelSummary,
  StockSummary,
  WarehouseLocation,
} from '../types';
import { LocationPicker } from './LocationPicker';
import { MycoSlotLogo } from './MycoSlotLogo';

interface Props {
  initialGrid: string[][];
  initialName: string;
  initialLocationId: string;
  initialShelfMeta?: Record<string, { open_sides?: string[]; access_mode?: string; tier?: string }>;
  initialProfile?: { forklift_count?: number; worker_count?: number; shift_hours?: number };
  locations: WarehouseLocation[];
  aiSurroundings?: AISurroundingsBrief;
  isEditMode: boolean;
  onClose?: () => void;
  onComplete: (locationId: string) => void;
}

interface EditableRow {
  sku_name: string;
  family: string;
  stock_qty: number;
  base_daily_demand: number;
  temp_zone: 'AMBIENT' | 'CHILLED';
}

const STEPS = [
  { id: 1, title: 'Your Warehouse' },
  { id: 2, title: 'Your Stock' },
  { id: 3, title: 'Floor Map' },
  { id: 4, title: 'Shelf Access' },
  { id: 5, title: 'Ready to Arrange' },
];

const FAMILY_OPTIONS = [
  { id: 'CHILLED_DAIRY', label: 'Fresh Milk, Curd & Dairy' },
  { id: 'FRESH_PRODUCE', label: 'Fresh Produce & Greens' },
  { id: 'FROZEN_MEATS_SEAFOOD', label: 'Frozen Meats & Ice Cream' },
  { id: 'DRY_RATIONS', label: 'Rice, Lentils & Dry Staples' },
  { id: 'COOKING_OILS_SPICES', label: 'Coconut Oil & Spices' },
  { id: 'BOTTLED_WATER', label: 'Bottled Water & Electrolytes' },
  { id: 'COLD_BEVERAGES', label: 'Chilled Drinks & Iced Tea' },
  { id: 'HOT_BEVERAGES', label: 'Tea, Coffee & Hot Malt' },
  { id: 'FESTIVE_BISCUITS', label: 'Biscuits & Confectionery' },
  { id: 'INSTANT_NOODLES', label: 'Instant Noodles & Soups' },
  { id: 'RAIN_GEAR', label: 'Umbrellas & Raincoats' },
  { id: 'MOSQUITO_CARE', label: 'Mosquito Coils & Repellents' },
  { id: 'COOLING_APPLIANCES', label: 'Fans & Cooling Appliances' },
  { id: 'SUN_AND_SKIN_CARE', label: 'Sunscreen, Talcum & ORS' },
  { id: 'COLD_AND_FLU_OTC', label: 'Samahan, Balms & Cold OTC' },
  { id: 'SCHOOL_STATIONERY', label: 'School Books & Stationery' },
  { id: 'LAUNDRY_AND_CLEANING', label: 'Detergents & Disinfectants' },
  { id: 'BABY_CARE', label: 'Diapers & Infant Formula' },
  { id: 'PERSONAL_HYGIENE', label: 'Soap, Shampoo & Hygiene' },
  { id: 'PACKAGING_AND_HARDWARE', label: 'Emergency Torches & Tape' },
];

const BRUSHES: Array<{ id: string; label: string; colorClass: string; desc: string }> = [
  { id: 'FORKLIFT_PATH', label: 'Forklift Path (Wide)', colorClass: 'bg-zinc-600 text-zinc-100', desc: 'Wide aisle for forklifts & carts' },
  { id: 'HUMAN_PATH', label: 'Human Shortcut', colorClass: 'bg-violet-600 text-white', desc: 'Narrow human walkway' },
  { id: 'SHELF', label: 'Storage Shelf', colorClass: 'bg-emerald-600 text-white', desc: 'Pallet or carton rack' },
  { id: 'COLD_STORAGE', label: 'Cold Room', colorClass: 'bg-sky-600 text-white', desc: 'Chilled storage area' },
  { id: 'COOLER_DOOR', label: 'Cooler Door', colorClass: 'bg-cyan-400 text-zinc-950', desc: 'Door into Cold Room' },
  { id: 'FORKLIFT_HOME', label: 'Lifting Cart Home', colorClass: 'bg-amber-400 text-zinc-950', desc: 'Forklift parking bay' },
  { id: 'DOCK_IN', label: 'Receiving Dock', colorClass: 'bg-blue-600 text-white', desc: 'Inbound lorry bay' },
  { id: 'DOCK_OUT', label: 'Dispatch Dock', colorClass: 'bg-indigo-600 text-white', desc: 'Outbound dispatch bay' },
  { id: 'WALL', label: 'Wall / Obstacle', colorClass: 'bg-zinc-950 text-zinc-300 border border-zinc-600', desc: 'Solid wall' },
  { id: 'EMPTY', label: 'Eraser / Open', colorClass: 'bg-zinc-200 dark:bg-zinc-800 text-zinc-700 dark:text-zinc-300', desc: 'Clear space' },
];

const CELL_COLORS: Record<string, string> = {
  EMPTY: 'bg-zinc-900/60',
  WALL: 'bg-zinc-950 border-zinc-700/80',
  SHELF: 'bg-emerald-600/85',
  COLD_STORAGE: 'bg-sky-700/85',
  COOLER_DOOR: 'bg-cyan-400',
  FORKLIFT_PATH: 'bg-zinc-600/80',
  HUMAN_PATH: 'bg-violet-600/85',
  FORKLIFT_HOME: 'bg-amber-400',
  DOCK_IN: 'bg-blue-500',
  DOCK_OUT: 'bg-indigo-500',
};

export const SetupWizard: React.FC<Props> = ({
  initialGrid,
  initialName,
  initialLocationId,
  initialShelfMeta = {},
  initialProfile = {},
  locations,
  aiSurroundings,
  isEditMode,
  onClose,
  onComplete,
}) => {
  const [step, setStep] = useState<number>(isEditMode ? 3 : 1);

  // Slide 1: Warehouse Profile
  const [warehouseName, setWarehouseName] = useState(initialName || 'Colombo Central Warehouse');
  const [locationId, setLocationId] = useState(initialLocationId || 'colombo_kelaniya');
  const [forkliftCount, setForkliftCount] = useState(initialProfile.forklift_count ?? 2);
  const [workerCount, setWorkerCount] = useState(initialProfile.worker_count ?? 8);
  const [shiftHours, setShiftHours] = useState(initialProfile.shift_hours ?? 8);
  const [showKeyInput, setShowKeyInput] = useState(false);
  const [geminiKey, setGeminiKey] = useState('');
  const [geminiSavedLabel, setGeminiSavedLabel] = useState<string | null>(null);

  // Slide 2: Stock Input & Snapshot
  const [stockMode, setStockMode] = useState<'sample' | 'upload' | 'manual'>('sample');
  const [stockSummary, setStockSummary] = useState<StockSummary | null>(null);
  const [stockBusy, setStockBusy] = useState(false);
  const [stockNotice, setStockNotice] = useState<string | null>(null);
  const [manualRows, setManualRows] = useState<EditableRow[]>([
    { sku_name: 'Folding Monsoon Umbrella', family: 'RAIN_GEAR', stock_qty: 180, base_daily_demand: 22, temp_zone: 'AMBIENT' },
    { sku_name: 'Mineral Water 1.5L Case', family: 'BOTTLED_WATER', stock_qty: 240, base_daily_demand: 48, temp_zone: 'AMBIENT' },
    { sku_name: 'Fresh Curd Pot 500g', family: 'CHILLED_DAIRY', stock_qty: 85, base_daily_demand: 30, temp_zone: 'CHILLED' },
  ]);

  // Slide 3: Floor Map Paint
  const [grid, setGrid] = useState<string[][]>(() => initialGrid.map((r) => [...r]));
  const [templates, setTemplates] = useState<LayoutTemplate[]>([]);
  const [brush, setBrush] = useState<string>('FORKLIFT_PATH');
  const [painting, setPainting] = useState(false);

  // Slide 4: Shelf Access & Vertical Layers Model
  const [shelfMeta, setShelfMeta] = useState<
    Record<string, { open_sides?: string[]; access_mode?: string; layers?: number; tier?: string }>
  >(() => ({ ...initialShelfMeta }));
  const [shelfModel, setShelfModel] = useState<{
    shelves: Record<string, ShelfCellModel>;
    summary: ShelfModelSummary;
  } | null>(null);
  const [selectedShelfKey, setSelectedShelfKey] = useState<string | null>(null);

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function refreshInventorySummary() {
    try {
      const r = await fetch('/api/inventory/summary');
      if (r.ok) {
        setStockSummary(await r.json());
      }
    } catch {
      // ignore
    }
  }

  async function runShelfAnalyze(nextMeta = shelfMeta) {
    try {
      const res = await fetch('/api/layout/analyze', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ grid, shelf_meta: nextMeta }),
      });
      if (res.ok) {
        const data = await res.json();
        setShelfModel(data);
        const keys = Object.keys(data.shelves || {});
        if (!selectedShelfKey || !data.shelves[selectedShelfKey]) {
          setSelectedShelfKey(keys[0] || null);
        }
      }
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    refreshInventorySummary();
    fetch('/api/layout/templates')
      .then((r) => r.json())
      .then((d) => setTemplates(d.templates || []))
      .catch(() => {});
    fetch('/api/ai/config')
      .then((r) => r.json())
      .then((d) => {
        if (d.gemini_configured) setGeminiSavedLabel(d.mode_label);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (step === 4) {
      runShelfAnalyze(shelfMeta);
    }
  }, [step]);

  async function handleSaveGeminiKey() {
    const res = await fetch('/api/ai/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ gemini_api_key: geminiKey }),
    });
    if (res.ok) {
      const d = await res.json();
      setGeminiSavedLabel(d.mode_label);
      setShowKeyInput(false);
    }
  }

  async function handleStockFileUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setStockBusy(true);
    setStockNotice(null);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const q = new URLSearchParams({ location_id: locationId });
      const res = await fetch(`/api/upload-csv?${q.toString()}`, { method: 'POST', body: fd });
      if (res.ok) {
        await refreshInventorySummary();
        setStockNotice(`Loaded "${file.name}" and analyzed your item speeds.`);
      }
    } finally {
      setStockBusy(false);
    }
  }

  async function handleLoadAnnualFlow() {
    setStockBusy(true);
    setStockNotice(null);
    try {
      const q = new URLSearchParams({ location_id: locationId });
      const res = await fetch(`/api/load-sample-flow?${q.toString()}`, { method: 'POST' });
      if (res.ok) {
        const d = await res.json();
        await refreshInventorySummary();
        const fs = d.flow_analysis_summary;
        setStockNotice(
          fs
            ? `Analyzed ${fs.days_analyzed} days (${fs.total_rows.toLocaleString()} daily flow rows across ${fs.unique_skus} products & ${fs.categories_covered} categories).`
            : 'Loaded 365-day Sri Lankan warehouse stock flow.'
        );
      }
    } finally {
      setStockBusy(false);
    }
  }

  async function handleSaveManualRows() {
    setStockBusy(true);
    setStockNotice(null);
    try {
      const res = await fetch('/api/inventory/table', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ items: manualRows.filter((r) => r.sku_name.trim().length > 0) }),
      });
      if (res.ok) {
        setStockSummary(await res.json());
        setStockNotice('Your items were added and ranked by selling velocity.');
      }
    } finally {
      setStockBusy(false);
    }
  }

  function paintCell(r: number, c: number) {
    setGrid((prev) => {
      if (prev[r][c] === brush) return prev;
      const copy = prev.map((row) => [...row]);
      copy[r][c] = brush;
      return copy;
    });
  }

  function applyTemplate(tpl: LayoutTemplate) {
    setGrid(tpl.grid.map((r) => [...r]));
    if (!warehouseName || templates.some((t) => t.name === warehouseName)) {
      setWarehouseName(tpl.name);
    }
    setShelfMeta({});
    setError(null);
  }

  function clearInterior() {
    setGrid((prev) =>
      prev.map((row, r) =>
        row.map((_, c) =>
          r === 0 || r === prev.length - 1 || c === 0 || c === row.length - 1 ? 'WALL' : 'EMPTY'
        )
      )
    );
    setShelfMeta({});
  }

  function toggleSideForSelected(side: 'N' | 'S' | 'E' | 'W') {
    if (!selectedShelfKey || !shelfModel?.shelves[selectedShelfKey]) return;
    const current = shelfModel.shelves[selectedShelfKey];
    const sides = new Set(current.open_sides);
    if (sides.has(side)) sides.delete(side);
    else sides.add(side);
    const nextSides = ['N', 'S', 'E', 'W'].filter((s) => sides.has(s as 'N' | 'S' | 'E' | 'W'));
    const nextMeta = {
      ...shelfMeta,
      [selectedShelfKey]: {
        ...(shelfMeta[selectedShelfKey] || {}),
        open_sides: nextSides,
        access_mode: nextSides.length === 0 ? 'BLOCKED' : nextSides.length === 1 ? 'ONE_SIDED' : 'TWO_SIDED',
        layers: current.layers ?? 2,
        tier: current.tier,
      },
    };
    setShelfMeta(nextMeta);
    runShelfAnalyze(nextMeta);
  }

  function setAccessPresetForSelected(mode: 'ONE_SIDED' | 'TWO_SIDED') {
    if (!selectedShelfKey || !shelfModel?.shelves[selectedShelfKey]) return;
    const current = shelfModel.shelves[selectedShelfKey];
    const candidateSides = current.auto_open_sides.length > 0 ? current.auto_open_sides : ['W', 'E'];
    const nextSides =
      mode === 'ONE_SIDED'
        ? [candidateSides[0] || 'W']
        : candidateSides.length >= 2
          ? candidateSides.slice(0, 2)
          : ['W', 'E'];
    const nextMeta = {
      ...shelfMeta,
      [selectedShelfKey]: {
        ...(shelfMeta[selectedShelfKey] || {}),
        open_sides: nextSides,
        access_mode: mode,
        layers: current.layers ?? 2,
        tier: current.tier,
      },
    };
    setShelfMeta(nextMeta);
    runShelfAnalyze(nextMeta);
  }

  function setLayersForSelected(layers: number) {
    if (!selectedShelfKey || !shelfModel?.shelves[selectedShelfKey]) return;
    const current = shelfModel.shelves[selectedShelfKey];
    const nextMeta = {
      ...shelfMeta,
      [selectedShelfKey]: {
        ...(shelfMeta[selectedShelfKey] || {}),
        open_sides: current.open_sides,
        layers,
        tier: layers >= 3 ? 'HEAVY_BASE' : 'STANDARD_MID',
      },
    };
    setShelfMeta(nextMeta);
    runShelfAnalyze(nextMeta);
  }

  function applyLayersToAllShelves(layers: number) {
    if (!shelfModel?.shelves) return;
    const nextMeta = { ...shelfMeta };
    for (const [k, s] of Object.entries(shelfModel.shelves)) {
      nextMeta[k] = {
        ...(nextMeta[k] || {}),
        open_sides: s.open_sides,
        layers,
        tier: layers >= 3 ? 'HEAVY_BASE' : 'STANDARD_MID',
      };
    }
    setShelfMeta(nextMeta);
    runShelfAnalyze(nextMeta);
  }

  const flat = grid.flat();
  const isGridValid =
    flat.includes('DOCK_OUT') &&
    flat.includes('DOCK_IN') &&
    flat.includes('SHELF') &&
    flat.includes('FORKLIFT_PATH');

  async function handleFinishWizard() {
    if (!isGridValid) {
      setError('Please include a Receiving Dock, Dispatch Dock, Shelf, and Forklift Path.');
      setStep(3);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const res = await fetch('/api/layout', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: warehouseName,
          location_id: locationId,
          grid,
          shelf_meta: shelfMeta,
          profile: {
            forklift_count: forkliftCount,
            worker_count: workerCount,
            shift_hours: shiftHours,
          },
          setup_complete: true,
        }),
      });
      if (!res.ok) {
        const msg = await res.json();
        setError(msg.detail || 'Could not save setup.');
        return;
      }
      onComplete(locationId);
    } finally {
      setSaving(false);
    }
  }

  const selectedShelf = selectedShelfKey && shelfModel?.shelves[selectedShelfKey] ? shelfModel.shelves[selectedShelfKey] : null;

  return (
    <div
      className="fixed inset-0 z-50 overflow-y-auto wizard-animated-bg text-zinc-100"
      onMouseUp={() => setPainting(false)}
      onMouseLeave={() => setPainting(false)}
    >
      {/* Drifting dot mesh + ambient glowing orbs */}
      <div className="pointer-events-none fixed inset-0 wizard-dot-mesh opacity-60" />
      <div className="pointer-events-none fixed -top-24 -left-24 h-96 w-96 rounded-full bg-emerald-500/20 blur-3xl wizard-orb" />
      <div className="pointer-events-none fixed -bottom-24 -right-24 h-96 w-96 rounded-full bg-cyan-500/20 blur-3xl wizard-orb" />

      <div className="relative z-10 min-h-screen flex flex-col items-center justify-center p-4 sm:p-6">
        {/* Top Brand + Simple Step Indicator */}
        <div className="w-full max-w-4xl mb-5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <MycoSlotLogo size={40} className="drop-shadow-[0_6px_18px_rgba(16,185,129,0.32)]" />
            <div>
              <div className="text-base font-extrabold tracking-tight text-white leading-tight">
                Myco<span className="text-emerald-400">Slot</span>
              </div>
              <div className="text-[11px] font-medium text-emerald-300/85">
                Step {step} of 5 &bull; {STEPS[step - 1].title}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            {STEPS.map((s) => {
              const done = s.id < step;
              const active = s.id === step;
              return (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => (isEditMode || s.id <= step) && setStep(s.id)}
                  className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition ${
                    active
                      ? 'bg-emerald-500 text-zinc-950 font-semibold shadow-sm'
                      : done
                        ? 'bg-emerald-500/20 text-emerald-200 border border-emerald-500/30'
                        : 'bg-white/5 text-zinc-400 border border-white/10'
                  }`}
                >
                  {s.id}. {s.title}
                </button>
              );
            })}
            {isEditMode && onClose && (
              <button
                type="button"
                onClick={onClose}
                className="ml-2 rounded-lg bg-white/10 p-1.5 text-zinc-300 hover:bg-white/20"
                aria-label="Close Setup"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>
        </div>

        {/* Centered Glassmorphic Slide Card */}
        <div
          key={step}
          className="page-enter w-full max-w-4xl rounded-2xl border border-white/15 bg-zinc-950/75 backdrop-blur-2xl p-6 sm:p-8 shadow-[0_24px_64px_-16px_rgba(0,0,0,0.65)] ring-1 ring-inset ring-white/5 space-y-6"
        >
          {/* SLIDE 1: YOUR WAREHOUSE */}
          {step === 1 && (
            <div className="space-y-6">
              <div>
                <h2 className="text-xl font-bold text-white flex items-center gap-2">
                  <Warehouse className="h-5 w-5 text-emerald-400" />
                  Tell us about your warehouse
                </h2>
                <p className="text-sm text-zinc-400 mt-1">
                  We use your city weather, team size, and equipment count to keep aisles clear and stock close to dispatch.
                </p>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <label className="space-y-1.5 block">
                  <span className="text-xs font-medium text-zinc-300">Warehouse Name</span>
                  <input
                    type="text"
                    value={warehouseName}
                    onChange={(e) => setWarehouseName(e.target.value)}
                    className="w-full rounded-xl border border-white/15 bg-white/5 px-3.5 py-2.5 text-sm text-white focus:border-emerald-400 focus:outline-none"
                    placeholder="e.g., Kelaniya Main Depot"
                  />
                </label>

                <div className="space-y-1.5 block">
                  <span className="text-xs font-medium text-zinc-300 flex items-center gap-1.5">
                    <MapPin className="h-3.5 w-3.5 text-emerald-400" />
                    Location City (search any city or select hub)
                  </span>
                  <LocationPicker
                    value={locationId}
                    locations={locations}
                    onChange={setLocationId}
                    variant="wizard"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                <label className="rounded-xl border border-white/10 bg-white/5 p-3.5 space-y-1">
                  <span className="text-xs text-zinc-400">Forklifts / Lifting Carts</span>
                  <input
                    type="number"
                    min={1}
                    max={25}
                    value={forkliftCount}
                    onChange={(e) => setForkliftCount(Number(e.target.value) || 1)}
                    className="w-full bg-transparent text-xl font-bold text-white focus:outline-none"
                  />
                </label>
                <label className="rounded-xl border border-white/10 bg-white/5 p-3.5 space-y-1">
                  <span className="text-xs text-zinc-400">Floor Pickers &amp; Staff</span>
                  <input
                    type="number"
                    min={1}
                    max={100}
                    value={workerCount}
                    onChange={(e) => setWorkerCount(Number(e.target.value) || 1)}
                    className="w-full bg-transparent text-xl font-bold text-white focus:outline-none"
                  />
                </label>
                <label className="rounded-xl border border-white/10 bg-white/5 p-3.5 space-y-1">
                  <span className="text-xs text-zinc-400">Hours per Shift</span>
                  <input
                    type="number"
                    min={4}
                    max={24}
                    value={shiftHours}
                    onChange={(e) => setShiftHours(Number(e.target.value) || 8)}
                    className="w-full bg-transparent text-xl font-bold text-white focus:outline-none"
                  />
                </label>
              </div>

              <div className="rounded-xl border border-white/10 bg-white/5 p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs text-zinc-300">
                    <Sparkles className="h-4 w-4 text-emerald-400" />
                    <span>
                      AI Engine:{' '}
                      <strong className="text-white">
                        {geminiSavedLabel || 'Built-in Statistical AI (Ready)'}
                      </strong>
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setShowKeyInput(!showKeyInput)}
                    className="inline-flex items-center gap-1.5 text-xs text-emerald-400 hover:text-emerald-300"
                  >
                    <KeyRound className="h-3.5 w-3.5" />
                    {showKeyInput ? 'Hide Key' : 'Optional: Connect Gemini Key'}
                  </button>
                </div>
                {showKeyInput && (
                  <div className="mt-3 flex gap-2">
                    <input
                      type="password"
                      value={geminiKey}
                      onChange={(e) => setGeminiKey(e.target.value)}
                      placeholder="Paste Gemini API key (optional — works offline without it)"
                      className="flex-1 rounded-lg border border-white/15 bg-zinc-900 px-3 py-1.5 text-xs text-white focus:border-emerald-400 focus:outline-none"
                    />
                    <button
                      type="button"
                      onClick={handleSaveGeminiKey}
                      className="rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-emerald-400"
                    >
                      Save Key
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* SLIDE 2: YOUR STOCK */}
          {step === 2 && (
            <div className="space-y-5">
              <div>
                <h2 className="text-xl font-bold text-white flex items-center gap-2">
                  <PackagePlus className="h-5 w-5 text-emerald-400" />
                  Add your current warehouse stock
                </h2>
                <p className="text-sm text-zinc-400 mt-1">
                  We analyze what sells fastest and what needs cooling before suggesting your best floor layout.
                </p>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <button
                  type="button"
                  onClick={() => setStockMode('sample')}
                  className={`rounded-xl border p-3.5 text-left transition ${
                    stockMode === 'sample'
                      ? 'border-emerald-400 bg-emerald-500/15'
                      : 'border-white/10 bg-white/5 hover:border-white/25'
                  }`}
                >
                  <div className="text-sm font-semibold text-white">Use Demo Stock</div>
                  <div className="text-xs text-zinc-400 mt-0.5">Ready-made Sri Lankan retail &amp; cold items</div>
                </button>
                <button
                  type="button"
                  onClick={() => setStockMode('upload')}
                  className={`rounded-xl border p-3.5 text-left transition ${
                    stockMode === 'upload'
                      ? 'border-emerald-400 bg-emerald-500/15'
                      : 'border-white/10 bg-white/5 hover:border-white/25'
                  }`}
                >
                  <div className="text-sm font-semibold text-white">Upload Stock File</div>
                  <div className="text-xs text-zinc-400 mt-0.5">Import your spreadsheet (.csv)</div>
                </button>
                <button
                  type="button"
                  onClick={() => setStockMode('manual')}
                  className={`rounded-xl border p-3.5 text-left transition ${
                    stockMode === 'manual'
                      ? 'border-emerald-400 bg-emerald-500/15'
                      : 'border-white/10 bg-white/5 hover:border-white/25'
                  }`}
                >
                  <div className="text-sm font-semibold text-white">Enter Items in Table</div>
                  <div className="text-xs text-zinc-400 mt-0.5">Add or edit products directly here</div>
                </button>
              </div>

              {stockMode === 'sample' && (
                <div className="rounded-xl border border-white/10 bg-white/5 p-4 flex flex-wrap items-center justify-between gap-3">
                  <div className="text-xs text-zinc-300 space-y-0.5 max-w-md">
                    <div className="font-semibold text-white">365-Day Annual Warehouse Flow (100 Products • 20 Categories)</div>
                    <div className="text-zinc-400">
                      Includes Milk boxes, Fans, Umbrellas, Samahan, School Books, Rice, Oils, Ice Cream, Diapers &amp; more across a full Sri Lankan year.
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <a
                      href="/api/samples/annual-flow-csv"
                      download="sri_lanka_annual_warehouse_flow_2025.csv"
                      className="rounded-lg border border-white/15 bg-white/5 px-3 py-2 text-xs font-medium text-zinc-200 hover:bg-white/10"
                    >
                      Download 365d CSV
                    </a>
                    <button
                      type="button"
                      disabled={stockBusy}
                      onClick={handleLoadAnnualFlow}
                      className="rounded-lg bg-emerald-500 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-emerald-400"
                    >
                      {stockBusy ? 'Analyzing 36,500 rows...' : 'Load & Analyze 365d Flow'}
                    </button>
                  </div>
                </div>
              )}

              {stockMode === 'upload' && (
                <div className="space-y-2.5">
                  <label className="flex flex-col items-center justify-center rounded-xl border-2 border-dashed border-white/20 bg-white/5 p-6 cursor-pointer hover:border-emerald-400 transition">
                    <Upload className="h-6 w-6 text-emerald-400 mb-2" />
                    <span className="text-sm font-medium text-white">Click to upload your yearly stock-flow or shift spreadsheet (.csv)</span>
                    <span className="text-xs text-zinc-400 mt-1">Supports 365-day sales flow (date, sku_name, units_sold, closing_stock, unit_pack) or snapshot sheets</span>
                    <input type="file" accept=".csv" onChange={handleStockFileUpload} className="hidden" />
                  </label>
                  <div className="text-right">
                    <a
                      href="/api/samples/annual-flow-csv"
                      download="sri_lanka_annual_warehouse_flow_2025.csv"
                      className="text-xs text-emerald-400 hover:underline"
                    >
                      Download sample 365-day template (.csv)
                    </a>
                  </div>
                </div>
              )}

              {stockMode === 'manual' && (
                <div className="space-y-2.5">
                  <div className="max-h-48 overflow-y-auto rounded-xl border border-white/10">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-white/5 text-zinc-400">
                        <tr>
                          <th className="px-2.5 py-2">Product Name</th>
                          <th className="px-2.5 py-2">Category</th>
                          <th className="px-2.5 py-2">Qty</th>
                          <th className="px-2.5 py-2">Sold / Day</th>
                          <th className="px-2.5 py-2">Storage</th>
                          <th className="px-2 py-2" />
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/10">
                        {manualRows.map((row, idx) => (
                          <tr key={idx}>
                            <td className="p-1.5">
                              <input
                                type="text"
                                value={row.sku_name}
                                onChange={(e) => {
                                  const next = [...manualRows];
                                  next[idx] = { ...next[idx], sku_name: e.target.value };
                                  setManualRows(next);
                                }}
                                className="w-full rounded bg-zinc-900 border border-white/10 px-2 py-1 text-white"
                              />
                            </td>
                            <td className="p-1.5">
                              <select
                                value={row.family}
                                onChange={(e) => {
                                  const next = [...manualRows];
                                  next[idx] = { ...next[idx], family: e.target.value };
                                  setManualRows(next);
                                }}
                                className="rounded bg-zinc-900 border border-white/10 px-2 py-1 text-white"
                              >
                                {FAMILY_OPTIONS.map((f) => (
                                  <option key={f.id} value={f.id}>{f.label}</option>
                                ))}
                              </select>
                            </td>
                            <td className="p-1.5">
                              <input
                                type="number"
                                min={0}
                                value={row.stock_qty}
                                onChange={(e) => {
                                  const next = [...manualRows];
                                  next[idx] = { ...next[idx], stock_qty: Number(e.target.value) || 0 };
                                  setManualRows(next);
                                }}
                                className="w-16 rounded bg-zinc-900 border border-white/10 px-2 py-1 text-white"
                              />
                            </td>
                            <td className="p-1.5">
                              <input
                                type="number"
                                min={1}
                                value={row.base_daily_demand}
                                onChange={(e) => {
                                  const next = [...manualRows];
                                  next[idx] = { ...next[idx], base_daily_demand: Number(e.target.value) || 1 };
                                  setManualRows(next);
                                }}
                                className="w-16 rounded bg-zinc-900 border border-white/10 px-2 py-1 text-white"
                              />
                            </td>
                            <td className="p-1.5">
                              <select
                                value={row.temp_zone}
                                onChange={(e) => {
                                  const next = [...manualRows];
                                  next[idx] = { ...next[idx], temp_zone: e.target.value as 'AMBIENT' | 'CHILLED' };
                                  setManualRows(next);
                                }}
                                className="rounded bg-zinc-900 border border-white/10 px-2 py-1 text-white"
                              >
                                <option value="AMBIENT">Ambient</option>
                                <option value="CHILLED">Chilled</option>
                              </select>
                            </td>
                            <td className="p-1.5 text-right">
                              <button
                                type="button"
                                onClick={() => setManualRows(manualRows.filter((_, i) => i !== idx))}
                                className="text-zinc-500 hover:text-rose-400"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="flex items-center justify-between">
                    <button
                      type="button"
                      onClick={() =>
                        setManualRows([
                          ...manualRows,
                          { sku_name: '', family: 'DRY_RATIONS', stock_qty: 60, base_daily_demand: 12, temp_zone: 'AMBIENT' },
                        ])
                      }
                      className="inline-flex items-center gap-1 rounded-lg border border-white/15 px-3 py-1.5 text-xs text-zinc-200 hover:bg-white/10"
                    >
                      <Plus className="h-3.5 w-3.5" /> Add Item Row
                    </button>
                    <button
                      type="button"
                      disabled={stockBusy}
                      onClick={handleSaveManualRows}
                      className="rounded-lg bg-emerald-500 px-3.5 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-emerald-400"
                    >
                      {stockBusy ? 'Saving...' : 'Save Items to Stock'}
                    </button>
                  </div>
                </div>
              )}

              {stockNotice && (
                <div className="rounded-lg border border-emerald-400/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
                  {stockNotice}
                </div>
              )}

              {/* Stock Analysis Snapshot */}
              {stockSummary && (
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 pt-1">
                  <div className="rounded-xl border border-white/10 bg-white/5 p-3">
                    <div className="text-[11px] text-zinc-400">Products Tracked</div>
                    <div className="text-lg font-bold text-white">{stockSummary.total_skus.toLocaleString()}</div>
                  </div>
                  <div className="rounded-xl border border-white/10 bg-white/5 p-3">
                    <div className="text-[11px] text-zinc-400">Total Units</div>
                    <div className="text-lg font-bold text-white">{stockSummary.total_units.toLocaleString()}</div>
                  </div>
                  <div className="rounded-xl border border-white/10 bg-white/5 p-3">
                    <div className="text-[11px] text-zinc-400">Chilled Items</div>
                    <div className="text-lg font-bold text-sky-400">{stockSummary.chilled_skus.toLocaleString()}</div>
                  </div>
                  <div className="rounded-xl border border-white/10 bg-white/5 p-3">
                    <div className="text-[11px] text-zinc-400">Top Fast Seller</div>
                    <div className="text-xs font-semibold text-emerald-300 truncate mt-1">
                      {stockSummary.top_items[0]?.sku_name || 'Ready'}
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* SLIDE 3: FLOOR MAP */}
          {step === 3 && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-xl font-bold text-white flex items-center gap-2">
                    <Grid className="h-5 w-5 text-emerald-400" />
                    Pick or draw your floor map
                  </h2>
                  <p className="text-xs text-zinc-400 mt-0.5">
                    Pick a starter floorplan or click/drag to place shelves, Cold Room, cooler door, and separate Forklift vs. Human walkways.
                  </p>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {templates.map((tpl) => (
                    <button
                      key={tpl.template_id}
                      type="button"
                      onClick={() => applyTemplate(tpl)}
                      className="rounded-lg border border-white/15 bg-white/5 px-2.5 py-1 text-[11px] font-medium text-zinc-200 hover:border-emerald-400"
                    >
                      {tpl.name}
                    </button>
                  ))}
                  <button
                    type="button"
                    onClick={clearInterior}
                    className="rounded-lg border border-rose-500/40 px-2.5 py-1 text-[11px] font-medium text-rose-300 hover:bg-rose-500/10"
                  >
                    Blank Floor
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
                <div className="lg:col-span-4 grid grid-cols-2 lg:grid-cols-1 gap-1.5">
                  {BRUSHES.map((b) => {
                    const active = brush === b.id;
                    return (
                      <button
                        key={b.id}
                        type="button"
                        onClick={() => setBrush(b.id)}
                        className={`flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-left text-xs transition ${
                          active
                            ? 'border-emerald-400 bg-emerald-500/15'
                            : 'border-white/10 bg-white/5 hover:border-white/25'
                        }`}
                      >
                        <div className="flex items-center gap-2 min-w-0">
                          <span className={`inline-block h-3.5 w-3.5 rounded shrink-0 ${b.colorClass}`} />
                          <span className="font-medium text-white truncate">{b.label}</span>
                        </div>
                        <span className="text-[10px] text-zinc-400 hidden sm:inline truncate">{b.desc}</span>
                      </button>
                    );
                  })}
                </div>

                <div className="lg:col-span-8 rounded-xl border border-white/10 bg-zinc-950/90 p-3 select-none">
                  <div
                    className="grid gap-0.5"
                    style={{ gridTemplateColumns: `repeat(${grid[0]?.length || 20}, minmax(0, 1fr))` }}
                  >
                    {grid.map((row, r) =>
                      row.map((cell, c) => (
                        <div
                          key={`${r}-${c}`}
                          onMouseDown={() => {
                            setPainting(true);
                            paintCell(r, c);
                          }}
                          onMouseEnter={() => {
                            if (painting) paintCell(r, c);
                          }}
                          title={`Row ${r}, Col ${c}: ${cell}`}
                          className={`aspect-square rounded-[2px] cursor-crosshair border border-white/5 flex items-center justify-center text-[7px] font-bold ${
                            CELL_COLORS[cell] || 'bg-zinc-900'
                          }`}
                        >
                          {cell === 'DOCK_IN' && 'IN'}
                          {cell === 'DOCK_OUT' && 'OUT'}
                          {cell === 'FORKLIFT_HOME' && 'FL'}
                          {cell === 'COOLER_DOOR' && 'DR'}
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* SLIDE 4: SHELF ACCESS (1-SIDED / 2-SIDED + MODEL CHECK) */}
          {step === 4 && (
            <div className="space-y-4">
              <div>
                <h2 className="text-xl font-bold text-white flex items-center gap-2">
                  <Layers className="h-5 w-5 text-emerald-400" />
                  Shelf access &amp; floor check
                </h2>
                <p className="text-xs text-zinc-400 mt-0.5">
                  We checked every painted shelf against nearby aisles. Click any shelf on the map to adjust 1-sided vs. 2-sided picking or heavy-bottom rack tiers.
                </p>
              </div>

              {shelfModel && (
                <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-5">
                  <div className="rounded-xl border border-white/10 bg-white/5 p-2.5">
                    <div className="text-[10px] text-zinc-400">Total Shelves</div>
                    <div className="text-base font-bold text-white">{shelfModel.summary.total_shelves}</div>
                  </div>
                  <div className="rounded-xl border border-emerald-400/25 bg-emerald-500/10 p-2.5">
                    <div className="text-[10px] text-emerald-300">2-Sided Flow</div>
                    <div className="text-base font-bold text-emerald-300">{shelfModel.summary.two_sided_count}</div>
                  </div>
                  <div className="rounded-xl border border-cyan-400/25 bg-cyan-500/10 p-2.5">
                    <div className="text-[10px] text-cyan-300">1-Sided Wall/Aisle</div>
                    <div className="text-base font-bold text-cyan-300">{shelfModel.summary.one_sided_count}</div>
                  </div>
                  <div className="rounded-xl border border-amber-400/25 bg-amber-500/10 p-2.5">
                    <div className="text-[10px] text-amber-300">Blocked Shelves</div>
                    <div className="text-base font-bold text-amber-300">{shelfModel.summary.blocked_count}</div>
                  </div>
                  <div className="rounded-xl border border-white/10 bg-white/5 p-2.5">
                    <div className="text-[10px] text-zinc-400">Forklift-Reachable</div>
                    <div className="text-base font-bold text-white">{shelfModel.summary.forklift_accessible_count}</div>
                  </div>
                </div>
              )}

              <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
                {/* Interactive Shelf Map */}
                <div className="lg:col-span-7 rounded-xl border border-white/10 bg-zinc-950/90 p-3">
                  <div
                    className="grid gap-0.5"
                    style={{ gridTemplateColumns: `repeat(${grid[0]?.length || 20}, minmax(0, 1fr))` }}
                  >
                    {grid.map((row, r) =>
                      row.map((cell, c) => {
                        const key = `${r},${c}`;
                        const info = shelfModel?.shelves[key];
                        const isSel = selectedShelfKey === key;
                        let bg = CELL_COLORS[cell] || 'bg-zinc-900';
                        if (cell === 'SHELF' && info) {
                          bg =
                            info.access_mode === 'BLOCKED'
                              ? 'bg-amber-500 text-zinc-950'
                              : info.access_mode === 'ONE_SIDED'
                                ? 'bg-cyan-600 text-white'
                                : 'bg-emerald-500 text-zinc-950';
                        }
                        return (
                          <button
                            key={key}
                            type="button"
                            disabled={cell !== 'SHELF'}
                            onClick={() => cell === 'SHELF' && setSelectedShelfKey(key)}
                            title={info ? `Shelf (${key}) • ${info.access_mode} (${info.open_sides.join(',') || 'None'})` : cell}
                            className={`aspect-square rounded-[2px] flex items-center justify-center text-[7px] font-bold transition ${bg} ${
                              isSel ? 'ring-2 ring-white scale-110 z-10' : ''
                            } ${cell === 'SHELF' ? 'cursor-pointer hover:opacity-90' : 'opacity-65 cursor-default'}`}
                          >
                            {cell === 'SHELF' && info
                              ? info.access_mode === 'BLOCKED'
                                ? '!'
                                : info.access_mode === 'ONE_SIDED'
                                  ? '1S'
                                  : '2S'
                              : ''}
                          </button>
                        );
                      })
                    )}
                  </div>
                  <div className="mt-2.5 flex flex-wrap gap-4 text-[11px] text-zinc-400">
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-sm bg-emerald-500" /> 2-Sided (Fast Flow)
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-sm bg-cyan-600" /> 1-Sided Access
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-sm bg-amber-500" /> Blocked (Needs Aisle)
                    </span>
                  </div>
                </div>

                {/* Selected Shelf Inspector */}
                <div className="lg:col-span-5 rounded-xl border border-white/10 bg-white/5 p-4 space-y-4">
                  {selectedShelf ? (
                    <>
                      <div className="flex items-center justify-between border-b border-white/10 pb-2.5">
                        <div>
                          <div className="text-xs font-semibold text-white">
                            Shelf Bay ({selectedShelf.r}, {selectedShelf.c})
                          </div>
                          <div className="text-[11px] text-zinc-400">
                            {selectedShelf.forklift_accessible ? 'Forklift & Picker reachable' : 'Human walkway only'}
                          </div>
                        </div>
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                            selectedShelf.access_mode === 'TWO_SIDED'
                              ? 'bg-emerald-500/20 text-emerald-300'
                              : selectedShelf.access_mode === 'ONE_SIDED'
                                ? 'bg-cyan-500/20 text-cyan-300'
                                : 'bg-amber-500/20 text-amber-300'
                          }`}
                        >
                          {selectedShelf.access_mode.replace('_', '-')}
                        </span>
                      </div>

                      <div className="space-y-1.5">
                        <div className="text-xs font-medium text-zinc-300">Access Type</div>
                        <p className="text-[11px] text-zinc-400">
                          Only sides bordering an aisle can be picked from.
                        </p>
                        <div className="grid grid-cols-2 gap-2">
                          <button
                            type="button"
                            onClick={() => setAccessPresetForSelected('ONE_SIDED')}
                            className={`rounded-lg border py-1.5 text-xs font-semibold ${
                              selectedShelf.access_mode === 'ONE_SIDED'
                                ? 'border-cyan-400 bg-cyan-500/20 text-cyan-200'
                                : 'border-white/10 bg-white/5 text-zinc-300'
                            }`}
                          >
                            1-Sided Shelf
                          </button>
                          <button
                            type="button"
                            onClick={() => setAccessPresetForSelected('TWO_SIDED')}
                            className={`rounded-lg border py-1.5 text-xs font-semibold ${
                              selectedShelf.access_mode === 'TWO_SIDED'
                                ? 'border-emerald-400 bg-emerald-500/20 text-emerald-200'
                                : 'border-white/10 bg-white/5 text-zinc-300'
                            }`}
                          >
                            2-Sided Shelf
                          </button>
                        </div>
                      </div>

                      <div className="space-y-1.5">
                        <div className="text-xs font-medium text-zinc-300">Open Picking Sides</div>
                        <div className="grid grid-cols-4 gap-1.5">
                          {(['N', 'S', 'E', 'W'] as const).map((side) => {
                            const active = selectedShelf.open_sides.includes(side);
                            return (
                              <button
                                key={side}
                                type="button"
                                onClick={() => toggleSideForSelected(side)}
                                className={`rounded-lg border py-1.5 text-xs font-mono font-bold ${
                                  active
                                    ? 'border-emerald-400 bg-emerald-500/20 text-emerald-300'
                                    : 'border-white/10 bg-white/5 text-zinc-500'
                                }`}
                              >
                                {side}
                              </button>
                            );
                          })}
                        </div>
                      </div>

                      <div className="space-y-2">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-medium text-zinc-300">Rack Height (Vertical Layers)</span>
                          <span className="text-[10px] font-mono text-zinc-400">
                            {(selectedShelf.layers ?? 2) >= 2 ? 'Forklift required (2+ layers)' : 'Hand-pick only (1 layer)'}
                          </span>
                        </div>
                        <div className="grid grid-cols-2 gap-1.5">
                          {[
                            { count: 1, label: '1 Layer', hint: 'Walk-in hand-pick' },
                            { count: 2, label: '2 Layers', hint: 'Low rack • Forklift' },
                            { count: 3, label: '3 Layers', hint: 'Pallet rack • Forklift' },
                            { count: 4, label: '4 Layers', hint: 'High-bay • Forklift' },
                          ].map((lyr) => {
                            const currLayers = selectedShelf.layers ?? (selectedShelf.forklift_accessible ? 2 : 1);
                            const active = currLayers === lyr.count;
                            return (
                              <button
                                key={lyr.count}
                                type="button"
                                onClick={() => setLayersForSelected(lyr.count)}
                                className={`rounded-lg border px-2.5 py-1.5 text-left transition ${
                                  active
                                    ? 'border-emerald-400 bg-emerald-500/20 text-emerald-200'
                                    : 'border-white/10 bg-white/5 text-zinc-300 hover:border-white/25'
                                }`}
                              >
                                <div className="text-[11px] font-semibold">{lyr.label}</div>
                                <div className="text-[10px] text-zinc-400">{lyr.hint}</div>
                              </button>
                            );
                          })}
                        </div>
                        <button
                          type="button"
                          onClick={() =>
                            applyLayersToAllShelves(
                              selectedShelf.layers ?? (selectedShelf.forklift_accessible ? 2 : 1)
                            )
                          }
                          className="w-full rounded-lg border border-white/10 bg-white/5 py-1.5 text-[11px] font-medium text-zinc-300 hover:border-emerald-400/50 hover:text-white"
                        >
                          Apply {selectedShelf.layers ?? (selectedShelf.forklift_accessible ? 2 : 1)}-Layer Height to All Shelves
                        </button>
                      </div>
                    </>
                  ) : (
                    <div className="text-xs text-zinc-400 py-8 text-center">
                      Click any shelf cell on the map to view or change its 1-sided / 2-sided picking sides and rack layers.
                    </div>
                  )}

                  {shelfModel && (shelfModel.summary.forklift_mismatch_count ?? 0) > 0 && (
                    <div className="rounded-lg border border-amber-400/40 bg-amber-500/10 p-2.5 text-[11px] text-amber-200 flex items-start gap-2">
                      <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400" />
                      <span>
                        {shelfModel.summary.forklift_mismatch_count} multi-layer rack(s) border a narrow Human Path only. Multi-layer racks require a wide Forklift Path or should be set to 1 Layer.
                      </span>
                    </div>
                  )}

                  {shelfModel && shelfModel.summary.blocked_count > 0 && (
                    <div className="rounded-lg border border-amber-400/40 bg-amber-500/10 p-2.5 text-[11px] text-amber-200 flex items-start gap-2">
                      <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400" />
                      <span>
                        {shelfModel.summary.blocked_count} shelf cell(s) have no open aisle side. Go back to Floor Map to add a path or click a cell to assign an open side.
                      </span>
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* SLIDE 5: READY TO ARRANGE */}
          {step === 5 && (
            <div className="space-y-5">
              <div>
                <h2 className="text-xl font-bold text-white flex items-center gap-2">
                  <CheckCircle2 className="h-5 w-5 text-emerald-400" />
                  Your warehouse model is ready
                </h2>
                <p className="text-sm text-zinc-400 mt-1">
                  Here is how MycoSlot will organize shelves, routes, and supplier intake for{' '}
                  <strong className="text-white">{warehouseName}</strong>.
                </p>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="rounded-xl border border-white/10 bg-white/5 p-4 space-y-1">
                  <div className="text-xs font-semibold text-emerald-300">1. Sales-Speed Arrangement</div>
                  <p className="text-xs text-zinc-400">
                    Top-selling items ({stockSummary?.top_items[0]?.sku_name || 'fast movers'}) are staged closest to Dispatch on open 2-sided &amp; forklift-accessible bays.
                  </p>
                </div>
                <div className="rounded-xl border border-white/10 bg-white/5 p-4 space-y-1">
                  <div className="text-xs font-semibold text-cyan-300">2. Conflict-Free Paths</div>
                  <p className="text-xs text-zinc-400">
                    Forklifts stick to wide lanes around your {forkliftCount} cart bays while workers use human shortcuts with zero aisle waits.
                  </p>
                </div>
                <div className="rounded-xl border border-white/10 bg-white/5 p-4 space-y-1">
                  <div className="text-xs font-semibold text-amber-300">3. Surroundings Demand</div>
                  <p className="text-xs text-zinc-400">
                    {aiSurroundings?.executive_brief ||
                      'Live Sri Lankan weather & news adjust both order boosts and seasonal intake cuts (like umbrellas in sunny stretches).'}
                  </p>
                </div>
              </div>

              {aiSurroundings && aiSurroundings.intake_adjustments.length > 0 && (
                <div className="rounded-xl border border-white/10 bg-white/5 p-4 space-y-2">
                  <div className="text-xs font-semibold text-zinc-200">Initial Weather &amp; News Adjustments</div>
                  <div className="flex flex-wrap gap-2">
                    {aiSurroundings.intake_adjustments.slice(0, 4).map((adj) => (
                      <span
                        key={adj.family}
                        className={`rounded-full px-3 py-1 text-xs font-medium border ${
                          adj.action === 'REDUCE_INTAKE'
                            ? 'border-amber-400/40 bg-amber-500/15 text-amber-200'
                            : adj.action === 'INCREASE_ORDER'
                              ? 'border-emerald-400/40 bg-emerald-500/15 text-emerald-200'
                              : 'border-white/15 bg-white/5 text-zinc-300'
                        }`}
                      >
                        {adj.label}: {adj.delta_pct > 0 ? `+${adj.delta_pct}%` : `${adj.delta_pct}%`}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </div>
          )}

          {/* Footer Navigation */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-white/10 pt-4">
            <button
              type="button"
              disabled={step === 1 && !isEditMode}
              onClick={() => {
                if (step === 1 && isEditMode && onClose) onClose();
                else setStep((s) => Math.max(1, s - 1));
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 px-4 py-2 text-xs font-medium text-zinc-200 hover:bg-white/10 disabled:opacity-40"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back
            </button>

            <div className="flex items-center gap-2">
              {step < 5 ? (
                <button
                  type="button"
                  onClick={() => setStep((s) => Math.min(5, s + 1))}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-5 py-2 text-xs font-semibold text-zinc-950 hover:bg-emerald-400 shadow-lg shadow-emerald-500/20"
                >
                  Next: {STEPS[step].title}
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              ) : (
                <button
                  type="button"
                  disabled={saving}
                  onClick={handleFinishWizard}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-6 py-2.5 text-xs font-bold text-zinc-950 hover:bg-emerald-400 shadow-lg shadow-emerald-500/30 disabled:opacity-50"
                >
                  <Check className="h-4 w-4" />
                  {saving ? 'Saving...' : isEditMode ? 'Save Changes & Update Floor' : 'Open Workspace'}
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

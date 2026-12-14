import React, { Suspense, useCallback, useEffect, useRef, useState } from 'react';
import {
  Bell,
  CheckCircle2,
  CloudSun,
  Grid,
  Layers,
  Moon,
  Package,
  Printer,
  RotateCcw,
  ShieldAlert,
  Smartphone,
  Sun,
  Truck,
} from 'lucide-react';
import { DataAndWeatherPanel } from './components/DataAndWeatherPanel';
import { FloorLayoutAndTripsMap } from './components/FloorLayoutAndTripsMap';
import { LocationPicker } from './components/LocationPicker';
import { MycoSlotLogo } from './components/MycoSlotLogo';
import { PhoneConnectModal } from './components/PhoneConnectModal';
import { RecommendationsDrawer } from './components/RecommendationsDrawer';
import { SetupWizard } from './components/SetupWizard';
import { StockAndBuyingPage } from './components/StockAndBuyingPage';
import { TripAndCoolerScheduleTab } from './components/TripAndCoolerScheduleTab';

const LazyMobileScannerPage = React.lazy(() =>
  import('./components/MobileScannerPage').then((m) => ({ default: m.MobileScannerPage }))
);
import {
  ActiveTraceRoute,
  CurrencyMode,
  LayoutMove,
  WarehouseLocation,
  WarehousePlanResponse,
  formatMoney,
} from './types';

type SidebarPage = 'floor' | 'stock' | 'trips' | 'weather';

const NAV_ITEMS: Array<{ id: SidebarPage; label: string; icon: React.ComponentType<{ className?: string }> }> = [
  { id: 'floor', label: 'Floor Map', icon: Layers },
  { id: 'stock', label: 'Stock & Buying', icon: Package },
  { id: 'trips', label: 'Trips & Cooler', icon: Truck },
  { id: 'weather', label: 'Weather & News', icon: CloudSun },
];

export function App() {
  if (window.location.pathname.startsWith('/scan')) {
    return (
      <Suspense
        fallback={
          <div className="min-h-screen bg-zinc-950 text-zinc-400 flex items-center justify-center text-sm">
            Loading floor scanner...
          </div>
        }
      >
        <LazyMobileScannerPage />
      </Suspense>
    );
  }
  return <WarehouseDashboard />;
}

function WarehouseDashboard() {
  const [darkMode, setDarkMode] = useState<boolean>(() => {
    const saved = localStorage.getItem('mycoslot_theme');
    return saved ? saved === 'dark' : true;
  });

  const [locations, setLocations] = useState<WarehouseLocation[]>([]);
  const [locationId, setLocationId] = useState('colombo_kelaniya');
  const [currency, setCurrency] = useState<CurrencyMode>('LKR');

  const [weatherProfile, setWeatherProfile] = useState('live');
  const [activeSignalIds, setActiveSignalIds] = useState<string[] | null>(null);
  const [festivalPromo, setFestivalPromo] = useState(false);
  const [operationalNote, setOperationalNote] = useState('');
  const [maxRearrangements, setMaxRearrangements] = useState(8);

  const [plan, setPlan] = useState<WarehousePlanResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshingNews, setRefreshingNews] = useState(false);
  const [activePage, setActivePage] = useState<SidebarPage>('floor');
  const [activeTrace, setActiveTrace] = useState<ActiveTraceRoute | null>(null);
  const [approvedShift, setApprovedShift] = useState(false);

  const [showWizard, setShowWizard] = useState(false);
  const [showPhoneModal, setShowPhoneModal] = useState(false);
  const [showAlertsDrawer, setShowAlertsDrawer] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const lastScanIdRef = useRef<number>(0);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const root = document.documentElement;
    if (darkMode) {
      root.classList.add('dark');
      localStorage.setItem('mycoslot_theme', 'dark');
    } else {
      root.classList.remove('dark');
      localStorage.setItem('mycoslot_theme', 'light');
    }
  }, [darkMode]);

  const fetchPlan = useCallback(
    async (
      overrideSignalIds?: string[] | null,
      openWizardIfIncomplete = false,
      overrideLocationId?: string
    ) => {
      if (abortRef.current) {
        abortRef.current.abort();
      }
      const controller = new AbortController();
      abortRef.current = controller;

      setLoading(true);
      setErrorBanner(null);
      try {
        const effLoc = overrideLocationId || locationId;
        const signalsPayload = overrideSignalIds !== undefined ? overrideSignalIds : activeSignalIds;
        const payloadBody = JSON.stringify({
          location_id: effLoc,
          weather_profile: weatherProfile,
          active_signal_ids: signalsPayload,
          festival_promo_active: festivalPromo,
          operational_note: operationalNote,
          max_rearrangements: maxRearrangements,
        });

        let res: Response;
        try {
          res = await fetch('/api/plan', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            signal: controller.signal,
            body: payloadBody,
          });
        } catch (netErr) {
          if (netErr instanceof DOMException && netErr.name === 'AbortError') {
            throw netErr;
          }
          // Retry once on transient keep-alive/connection reset before surfacing an error
          await new Promise((r) => setTimeout(r, 350));
          if (controller.signal.aborted) {
            return;
          }
          res = await fetch('/api/plan', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            signal: controller.signal,
            body: payloadBody,
          });
        }

        if (!res.ok) {
          throw new Error(`Could not refresh warehouse plan (HTTP ${res.status}).`);
        }
        const json: WarehousePlanResponse = await res.json();
        setPlan(json);
        lastScanIdRef.current = json.last_scan_id || 0;
        if (signalsPayload === null && json.news_feed?.active_signal_ids) {
          setActiveSignalIds(json.news_feed.active_signal_ids);
        }
        if (openWizardIfIncomplete && json.layout_grid && !json.layout_grid.setup_complete) {
          setShowWizard(true);
        }
        setActiveTrace(null);
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return;
        }
        setErrorBanner(err instanceof Error ? err.message : 'Failed to load warehouse plan.');
      } finally {
        if (abortRef.current === controller) {
          setLoading(false);
        }
      }
    },
    [locationId, weatherProfile, activeSignalIds, festivalPromo, operationalNote, maxRearrangements]
  );

  const fetchPlanRef = useRef(fetchPlan);
  useEffect(() => {
    fetchPlanRef.current = fetchPlan;
  }, [fetchPlan]);

  useEffect(() => {
    fetch('/api/locations')
      .then((r) => r.json())
      .then((d) => setLocations(d.locations || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    fetchPlan(undefined, true);
  }, [locationId, weatherProfile, festivalPromo, maxRearrangements]);

  // Visibility-aware 2.5s sync polling for smartphone QR scans saved in SQLite
  useEffect(() => {
    const timer = setInterval(async () => {
      if (document.hidden) return;
      try {
        const res = await fetch('/api/qr/recent?limit=1');
        if (!res.ok) return;
        const d = await res.json();
        if (typeof d.last_scan_id === 'number' && d.last_scan_id > lastScanIdRef.current) {
          lastScanIdRef.current = d.last_scan_id;
          fetchPlanRef.current();
        }
      } catch {
        // Ignore transient poll errors
      }
    }, 2500);
    return () => clearInterval(timer);
  }, []);

  function handleToggleSignal(sigId: string) {
    const current = activeSignalIds ?? plan?.news_feed.active_signal_ids ?? [];
    const next = current.includes(sigId)
      ? current.filter((id) => id !== sigId)
      : [...current, sigId];
    setActiveSignalIds(next);
    fetchPlan(next);
  }

  async function handleRefreshNews() {
    setRefreshingNews(true);
    try {
      await fetch('/api/news?refresh=true');
      await fetchPlan(null);
    } finally {
      setRefreshingNews(false);
    }
  }

  async function handleUploadCsv(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setLoading(true);
    setErrorBanner(null);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const q = new URLSearchParams({
        location_id: locationId,
        weather_profile: weatherProfile,
        festival_promo_active: String(festivalPromo),
        max_rearrangements: String(maxRearrangements),
      });
      const res = await fetch(`/api/upload-csv?${q.toString()}`, {
        method: 'POST',
        body: fd,
      });
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        throw new Error(errBody.detail || `Upload failed (HTTP ${res.status}).`);
      }
      setPlan(await res.json());
      setActiveTrace(null);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Failed to upload CSV file.');
    } finally {
      setLoading(false);
    }
  }

  async function handleLoadAnnualFlow() {
    setLoading(true);
    try {
      const q = new URLSearchParams({
        location_id: locationId,
        weather_profile: weatherProfile,
        festival_promo_active: String(festivalPromo),
        max_rearrangements: String(maxRearrangements),
      });
      const res = await fetch(`/api/load-sample-flow?${q.toString()}`, {
        method: 'POST',
      });
      if (res.ok) {
        setPlan(await res.json());
        setActiveTrace(null);
      }
    } finally {
      setLoading(false);
    }
  }

  async function handleApplyRecommendation(id: number) {
    await fetch(`/api/recommendations/${id}/apply`, { method: 'POST' });
    await fetchPlan();
  }

  async function handleDismissRecommendation(id: number) {
    await fetch(`/api/recommendations/${id}/dismiss`, { method: 'POST' });
    await fetchPlan();
  }

  async function handleResetSetup() {
    setResetting(true);
    try {
      const res = await fetch('/api/setup/reset', { method: 'POST' });
      if (res.ok) {
        const fresh: WarehousePlanResponse = await res.json();
        setPlan(fresh);
        setLocationId('colombo_kelaniya');
        setWeatherProfile('live');
        setFestivalPromo(false);
        setOperationalNote('');
        setActivePage('floor');
        setApprovedShift(false);
        setActiveTrace(null);
        setConfirmReset(false);
        lastScanIdRef.current = fresh.last_scan_id || 0;
        setShowWizard(true);
      }
    } finally {
      setResetting(false);
    }
  }

  async function handleApproveShift() {
    if (!plan) return;
    await fetch('/api/shift/approve', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        shift_id: plan.shift_id,
        supervisor_name: 'Warehouse Shift Supervisor',
        approved_moves_count: plan.layout_plan.tier2_pulls.length,
      }),
    });
    setApprovedShift(true);
  }

  function traceMove(mv: LayoutMove) {
    const isT1 = mv.decision === 'APPROVED_TIER1_INBOUND';
    const traceId = `MV-${mv.sku_id}`;
    if (activeTrace?.id === traceId) {
      setActiveTrace(null);
      return;
    }
    const waypoints =
      mv.waypoints && mv.waypoints.length >= 2
        ? mv.waypoints
        : [
            { x: mv.from_x, y: mv.from_y, label: isT1 ? 'RCV' : mv.source_bin },
            { x: mv.target_x, y: mv.target_y, label: mv.target_surge_bay },
          ];
    setActiveTrace({
      id: traceId,
      title: `${mv.sku_name} → ${mv.target_surge_bay}`,
      color: isT1 ? '#10b981' : '#f59e0b',
      waypoints,
    });
  }

  const recommendations = plan?.recommendations || [];
  const pendingRecs = recommendations.filter((r) => r.status === 'PENDING');
  const allMoves = plan ? [...plan.layout_plan.tier1_inbound, ...plan.layout_plan.tier2_pulls] : [];

  return (
    <>
      <div className="min-h-screen w-full overflow-x-hidden flex flex-col lg:flex-row bg-zinc-50 dark:bg-zinc-950 text-zinc-900 dark:text-zinc-100 transition-colors">
      {/* Clean Left Sidebar */}
      <aside className="no-print lg:w-60 lg:shrink-0 border-b lg:border-b-0 lg:border-r border-zinc-200/90 dark:border-zinc-800/90 bg-white dark:bg-zinc-950 flex lg:flex-col justify-between p-3 lg:p-4 gap-3">
        <div className="flex lg:flex-col items-center lg:items-stretch gap-3 lg:gap-5 w-full">
          {/* Brand */}
          <div className="flex items-center gap-2.5 px-1 shrink-0">
            <MycoSlotLogo size={34} className="drop-shadow-sm" />
            <div className="hidden sm:block">
              <h1 className="text-[15px] font-extrabold tracking-tight text-zinc-900 dark:text-white leading-none">
                Myco<span className="text-emerald-600 dark:text-emerald-400">Slot</span>
              </h1>
              <p className="text-[10px] font-medium text-zinc-500 dark:text-zinc-400 mt-0.5 truncate max-w-[140px]">
                {plan?.layout_grid?.name || 'Smart Warehouse'}
              </p>
            </div>
          </div>

          {/* 4 Focused Pages */}
          <nav className="flex lg:flex-col gap-1 overflow-x-auto flex-1">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active = activePage === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setActivePage(item.id)}
                  className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-semibold transition whitespace-nowrap ${
                    active
                      ? 'bg-emerald-600 text-white shadow-sm'
                      : 'text-zinc-600 dark:text-zinc-400 hover:bg-zinc-100 dark:hover:bg-zinc-900'
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        {/* Sidebar Bottom Compact Shelf Health Card & Reset Setup */}
        <div className="hidden lg:flex flex-col gap-2.5">
          {plan?.layout_grid?.shelf_model?.summary && (
            <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-900 p-3 space-y-1.5 text-[11px]">
              <div className="font-semibold text-zinc-700 dark:text-zinc-200">Shelf Model Summary</div>
              <div className="flex justify-between text-zinc-500 dark:text-zinc-400">
                <span>2-Sided Flow</span>
                <span className="font-mono text-emerald-500 font-bold">
                  {plan.layout_grid.shelf_model.summary.two_sided_count}
                </span>
              </div>
              <div className="flex justify-between text-zinc-500 dark:text-zinc-400">
                <span>1-Sided Bays</span>
                <span className="font-mono text-cyan-500 font-bold">
                  {plan.layout_grid.shelf_model.summary.one_sided_count}
                </span>
              </div>
              {plan.layout_grid.shelf_model.summary.blocked_count > 0 && (
                <div className="flex justify-between text-amber-500 font-semibold">
                  <span>Blocked Cells</span>
                  <span className="font-mono">{plan.layout_grid.shelf_model.summary.blocked_count}</span>
                </div>
              )}
            </div>
          )}

          {!confirmReset ? (
            <button
              type="button"
              onClick={() => setConfirmReset(true)}
              className="w-full inline-flex items-center justify-center gap-1.5 rounded-xl border border-zinc-200 dark:border-zinc-800 px-3 py-2 text-xs font-medium text-zinc-500 dark:text-zinc-400 hover:border-rose-500/40 hover:text-rose-500 transition"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset Setup
            </button>
          ) : (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-2.5 space-y-2 text-[11px]">
              <div className="font-semibold text-rose-600 dark:text-rose-300">
                Restart from Slide 1?
              </div>
              <div className="flex gap-1.5">
                <button
                  type="button"
                  disabled={resetting}
                  onClick={handleResetSetup}
                  className="flex-1 rounded-lg bg-rose-600 px-2 py-1 font-semibold text-white hover:bg-rose-500 disabled:opacity-50"
                >
                  {resetting ? 'Resetting...' : 'Yes, Reset'}
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmReset(false)}
                  className="rounded-lg border border-zinc-300 dark:border-zinc-700 px-2 py-1 text-zinc-600 dark:text-zinc-300"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Clean Minimal Top Bar */}
        <header className="no-print sticky top-0 z-30 border-b border-zinc-200 dark:border-zinc-800 bg-white/95 dark:bg-zinc-950/90 backdrop-blur px-4 py-2.5 sm:px-6 flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex items-center gap-2.5">
            <h2 className="text-sm font-bold text-zinc-900 dark:text-zinc-100">
              {NAV_ITEMS.find((i) => i.id === activePage)?.label}
            </h2>
            <div className="hidden sm:block">
              <LocationPicker
                value={locationId}
                locations={locations}
                onChange={setLocationId}
                variant="topbar"
              />
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setShowWizard(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 px-2.5 py-1.5 text-xs font-medium text-zinc-700 dark:text-zinc-200 hover:border-emerald-500"
            >
              <Grid className="h-3.5 w-3.5 text-emerald-500" />
              Edit Layout
            </button>

            {/* Compact Reset Setup button on tablet/mobile widths where left sidebar bottom section is collapsed */}
            <div className="lg:hidden">
              {!confirmReset ? (
                <button
                  type="button"
                  onClick={() => setConfirmReset(true)}
                  aria-label="Reset Setup"
                  title="Reset Setup to Slide 1"
                  className="inline-flex items-center gap-1 rounded-lg border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 px-2 py-1.5 text-xs font-medium text-zinc-600 dark:text-zinc-300 hover:border-rose-500/40 hover:text-rose-500"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  <span className="hidden sm:inline">Reset</span>
                </button>
              ) : (
                <div className="inline-flex items-center gap-1 rounded-lg border border-rose-500/40 bg-rose-500/10 px-2 py-1 text-[11px]">
                  <button
                    type="button"
                    disabled={resetting}
                    onClick={handleResetSetup}
                    className="rounded bg-rose-600 px-2 py-0.5 font-semibold text-white hover:bg-rose-500 disabled:opacity-50"
                  >
                    {resetting ? '...' : 'Reset Slide 1'}
                  </button>
                  <button
                    type="button"
                    onClick={() => setConfirmReset(false)}
                    className="px-1.5 py-0.5 text-zinc-600 dark:text-zinc-300"
                  >
                    Cancel
                  </button>
                </div>
              )}
            </div>

            <button
              type="button"
              onClick={() => setShowPhoneModal(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1.5 text-xs font-semibold text-emerald-700 dark:text-emerald-300 hover:bg-emerald-500/20"
            >
              <Smartphone className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Phone Scanner</span>
            </button>

            {/* Usage & AI Notification Bell */}
            <button
              type="button"
              onClick={() => setShowAlertsDrawer(true)}
              aria-label="Open Usage and AI Recommendations"
              className="relative inline-flex items-center justify-center rounded-lg border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-1.5 text-zinc-700 dark:text-zinc-200 hover:border-emerald-500"
            >
              <Bell className="h-4 w-4" />
              {pendingRecs.length > 0 && (
                <span className="absolute -top-1.5 -right-1.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-amber-500 px-1 text-[10px] font-bold text-zinc-950">
                  {pendingRecs.length}
                </span>
              )}
            </button>

            <div className="inline-flex rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-100 dark:bg-zinc-900 p-0.5 text-[11px] font-mono font-bold">
              <button
                onClick={() => setCurrency('LKR')}
                className={`rounded px-2 py-1 transition ${
                  currency === 'LKR'
                    ? 'bg-white dark:bg-zinc-800 text-emerald-600 dark:text-emerald-400 shadow-sm'
                    : 'text-zinc-500'
                }`}
              >
                LKR
              </button>
              <button
                onClick={() => setCurrency('USD')}
                className={`rounded px-2 py-1 transition ${
                  currency === 'USD'
                    ? 'bg-white dark:bg-zinc-800 text-emerald-600 dark:text-emerald-400 shadow-sm'
                    : 'text-zinc-500'
                }`}
              >
                USD
              </button>
            </div>

            <button
              type="button"
              onClick={() => setDarkMode((d) => !d)}
              aria-label="Toggle Dark or Light Mode"
              className="inline-flex items-center justify-center rounded-lg border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-1.5 text-zinc-700 dark:text-zinc-300 hover:bg-zinc-100 dark:hover:bg-zinc-800 transition"
            >
              {darkMode ? <Sun className="h-4 w-4 text-amber-400" /> : <Moon className="h-4 w-4 text-zinc-700" />}
            </button>
          </div>
        </header>

        <main className="mx-auto w-full min-w-0 max-w-6xl px-4 py-5 sm:px-6 space-y-5 overflow-x-hidden">
          {/* Branded Print-Only Shift Sheet Header */}
          <div className="hidden print:flex items-center justify-between border-b border-zinc-300 pb-3 mb-4">
            <div className="flex items-center gap-2.5">
              <MycoSlotLogo size={32} />
              <div>
                <div className="text-base font-extrabold tracking-tight text-zinc-900">
                  Myco<span className="text-emerald-600">Slot</span> Shift Plan
                </div>
                <div className="text-xs text-zinc-600">
                  {plan?.layout_grid?.name || 'Smart Warehouse'} &bull; Shift {plan?.shift_id}
                </div>
              </div>
            </div>
            <div className="text-right text-[11px] font-mono text-zinc-600">
              Printed {new Date().toLocaleDateString()}
            </div>
          </div>

          {errorBanner && (
            <div className="no-print rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-700 dark:text-rose-200 flex items-center justify-between gap-2">
              <span className="flex items-center gap-2 font-medium">
                <ShieldAlert className="h-4 w-4 text-rose-500 shrink-0" />
                {errorBanner}
              </span>
              <div className="flex items-center gap-3 shrink-0">
                <button
                  type="button"
                  onClick={() => fetchPlan(undefined, true)}
                  className="rounded-md bg-rose-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-rose-500"
                >
                  Retry
                </button>
                <button
                  type="button"
                  onClick={() => setErrorBanner(null)}
                  className="text-rose-500 hover:underline font-semibold"
                >
                  Dismiss
                </button>
              </div>
            </div>
          )}

          {loading && !plan ? (
            <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-12 flex flex-col items-center justify-center gap-3 shadow-sm">
              <MycoSlotLogo size={42} className="animate-pulse" />
              <div className="text-sm font-medium text-zinc-500 dark:text-zinc-400">
                Loading your warehouse workspace...
              </div>
            </div>
          ) : (
            plan && (
              <div key={activePage} className="page-enter">
                {/* PAGE 1: FLOOR MAP */}
                {activePage === 'floor' && (
                  <div className="space-y-5">
                    {/* Compact 4-Cell KPIs */}
                    <section className="no-print grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-zinc-200/90 dark:border-zinc-800 bg-zinc-200 dark:bg-zinc-800 shadow-sm lg:grid-cols-4">
                      <div className="bg-white dark:bg-zinc-900 p-3.5">
                        <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
                          Shelf Updates
                        </div>
                        <div className="mt-1 flex items-baseline gap-2">
                          <span className="font-mono text-2xl font-bold text-zinc-900 dark:text-zinc-100">
                            {plan.summary_kpis.total_layout_updates}
                          </span>
                          <span className="text-[11px] font-mono text-zinc-500">
                            ({plan.summary_kpis.static_racks_preserved_pct}% fixed)
                          </span>
                        </div>
                      </div>

                      <div className="bg-white dark:bg-zinc-900 p-3.5">
                        <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
                          Empty Driving Cut
                        </div>
                        <div className="mt-1 flex items-baseline gap-2">
                          <span className="font-mono text-2xl font-bold text-emerald-600 dark:text-emerald-400">
                            {plan.summary_kpis.deadhead_saved_pct}%
                          </span>
                          <span className="text-[11px] font-mono text-zinc-500">
                            ({plan.summary_kpis.deadhead_meters_saved}m saved)
                          </span>
                        </div>
                      </div>

                      <div className="bg-white dark:bg-zinc-900 p-3.5">
                        <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
                          Aisle Wait
                        </div>
                        <div className="mt-1 flex items-baseline gap-2">
                          <span className="font-mono text-2xl font-bold text-emerald-600 dark:text-emerald-400">
                            {plan.summary_kpis.aisle_wait_minutes}m
                          </span>
                          <span className="text-[11px] font-mono text-zinc-500">
                            ({plan.summary_kpis.aisle_conflicts} conflicts)
                          </span>
                        </div>
                      </div>

                      <div className="bg-white dark:bg-zinc-900 p-3.5">
                        <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
                          Cooler Openings
                        </div>
                        <div className="mt-1 flex items-baseline gap-2">
                          <span className="font-mono text-2xl font-bold text-sky-600 dark:text-sky-400">
                            {plan.summary_kpis.batched_door_openings}
                          </span>
                          <span className="text-[11px] font-mono text-zinc-500">
                            (-{plan.summary_kpis.door_reduction_pct}%)
                          </span>
                        </div>
                      </div>
                    </section>

                    <FloorLayoutAndTripsMap
                      plan={plan}
                      activeTrace={activeTrace}
                      onClearTrace={() => setActiveTrace(null)}
                    />

                    {/* Recommended Shelf Arrangements */}
                    <section className="print-card rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-700 dark:text-zinc-200">
                            Front-Bay Shelf Arrangement ({allMoves.length} Active)
                          </h3>
                          <p className="text-xs text-zinc-500 dark:text-zinc-400 mt-0.5">
                            Arranged by live selling speed, co-pick affinity, and 1-sided/2-sided shelf access. Click a row to trace route.
                          </p>
                        </div>
                        <div className="no-print flex items-center gap-2">
                          <button
                            type="button"
                            onClick={handleApproveShift}
                            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold ${
                              approvedShift
                                ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-300 border border-emerald-500/40'
                                : 'bg-emerald-600 text-white hover:bg-emerald-500'
                            }`}
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            {approvedShift ? 'Approved' : 'Approve Shift'}
                          </button>
                          <button
                            type="button"
                            onClick={() => window.print()}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-300 dark:border-zinc-700 px-2.5 py-1.5 text-xs font-medium text-zinc-700 dark:text-zinc-200"
                          >
                            <Printer className="h-3.5 w-3.5" /> Print
                          </button>
                        </div>
                      </div>

                      {plan.layout_plan.suppressed_transient_skus.length > 0 && (
                        <div className="rounded-lg border border-amber-300/60 dark:border-amber-500/30 bg-amber-50/70 dark:bg-amber-950/30 px-3 py-2 text-xs text-amber-900 dark:text-amber-200 flex items-center gap-2">
                          <ShieldAlert className="h-4 w-4 shrink-0" />
                          <span>{plan.layout_plan.suppressed_transient_skus[0].reason}</span>
                        </div>
                      )}

                      {allMoves.length === 0 ? (
                        <div className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-4 text-xs text-zinc-500 dark:text-zinc-400">
                          Current floor arrangement is optimal. Try switching weather scenarios in <strong>Weather &amp; News</strong> or scanning items out on your phone.
                        </div>
                      ) : (
                        <div className="overflow-x-auto rounded-lg border border-zinc-200 dark:border-zinc-800">
                          <table className="w-full text-left text-xs">
                            <thead className="bg-zinc-50 dark:bg-zinc-950 text-zinc-500 dark:text-zinc-400 border-b border-zinc-200 dark:border-zinc-800">
                              <tr>
                                <th className="px-3 py-2">Move</th>
                                <th className="px-3 py-2">Product</th>
                                <th className="px-3 py-2">Bay Assignment</th>
                                <th className="px-3 py-2">Level</th>
                                <th className="px-3 py-2">Net Value</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-zinc-200 dark:divide-zinc-800">
                              {allMoves.map((mv) => {
                                const isT1 = mv.decision === 'APPROVED_TIER1_INBOUND';
                                const isTracing = activeTrace?.id === `MV-${mv.sku_id}`;
                                return (
                                  <tr
                                    key={mv.sku_id}
                                    onClick={() => traceMove(mv)}
                                    className={`cursor-pointer transition ${
                                      isTracing ? 'bg-emerald-500/10' : 'hover:bg-zinc-50 dark:hover:bg-zinc-800/50'
                                    }`}
                                  >
                                    <td className="px-3 py-2">
                                      <span
                                        className={`inline-flex rounded px-2 py-0.5 text-[10px] font-semibold ${
                                          isT1
                                            ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                                            : 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                                        }`}
                                      >
                                        {isT1 ? 'Lorry Drop' : 'Rack Pull'}
                                      </span>
                                    </td>
                                    <td className="px-3 py-2 font-medium text-zinc-900 dark:text-zinc-100">
                                      {mv.sku_name}
                                      <div className="text-[10px] text-zinc-500">{mv.co_pick_group}</div>
                                    </td>
                                    <td className="px-3 py-2 font-mono text-zinc-700 dark:text-zinc-300">
                                      {isT1 ? 'RCV' : mv.source_bin} &rarr;{' '}
                                      <span className="font-bold text-emerald-600 dark:text-emerald-400">
                                        {mv.target_surge_bay}
                                      </span>
                                    </td>
                                    <td className="px-3 py-2 font-mono text-[11px] text-zinc-500">
                                      {mv.ergonomic_tier.replace('_', ' ')}
                                    </td>
                                    <td className="px-3 py-2 font-mono font-bold text-emerald-600 dark:text-emerald-400">
                                      +{formatMoney(mv.net_gain_selected_usd, currency, plan.parameters.usd_to_lkr)}
                                    </td>
                                  </tr>
                                );
                              })}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </section>
                  </div>
                )}

                {/* PAGE 2: STOCK & BUYING */}
                {activePage === 'stock' && (
                  <StockAndBuyingPage
                    plan={plan}
                    currency={currency}
                    locationId={locationId}
                    weatherProfile={weatherProfile}
                    festivalPromo={festivalPromo}
                    activeSignalIds={activeSignalIds ?? plan.news_feed.active_signal_ids}
                    operationalNote={operationalNote}
                    onUploadCsv={handleUploadCsv}
                    onLoadAnnualFlow={handleLoadAnnualFlow}
                    onOpenPhoneModal={() => setShowPhoneModal(true)}
                  />
                )}

                {/* PAGE 3: TRIPS & COOLER */}
                {activePage === 'trips' && (
                  <div className="space-y-5">
                    <FloorLayoutAndTripsMap
                      plan={plan}
                      activeTrace={activeTrace}
                      onClearTrace={() => setActiveTrace(null)}
                    />
                    <TripAndCoolerScheduleTab
                      plan={plan}
                      activeTrace={activeTrace}
                      onTraceRoute={setActiveTrace}
                    />
                  </div>
                )}

                {/* PAGE 4: WEATHER & NEWS */}
                {activePage === 'weather' && (
                  <div className="space-y-5">
                    <DataAndWeatherPanel
                      plan={plan}
                      weatherProfile={weatherProfile}
                      activeSignalIds={activeSignalIds ?? plan.news_feed.active_signal_ids}
                      festivalPromo={festivalPromo}
                      operationalNote={operationalNote}
                      maxRearrangements={maxRearrangements}
                      loading={loading}
                      refreshingNews={refreshingNews}
                      onChangeProfile={setWeatherProfile}
                      onToggleSignal={handleToggleSignal}
                      onRefreshNews={handleRefreshNews}
                      onToggleFestival={setFestivalPromo}
                      onChangeNote={setOperationalNote}
                      onChangeMaxMoves={setMaxRearrangements}
                      onOptimize={() => fetchPlan()}
                    />

                    {/* AI Surroundings Forecast Breakdown */}
                    {plan.ai_surroundings && (
                      <section className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 space-y-3">
                        <div className="flex items-center justify-between gap-2">
                          <div className="text-xs font-semibold uppercase tracking-wider text-zinc-700 dark:text-zinc-200">
                            Surroundings AI Intake Guidance ({plan.ai_surroundings.mode_label})
                          </div>
                        </div>
                        <p className="text-xs text-zinc-600 dark:text-zinc-300">
                          {plan.ai_surroundings.executive_brief}
                        </p>
                        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                          {plan.ai_surroundings.intake_adjustments.map((adj) => (
                            <div
                              key={adj.family}
                              className={`rounded-lg border p-3 text-xs ${
                                adj.action === 'REDUCE_INTAKE'
                                  ? 'border-amber-400/40 bg-amber-50/50 dark:bg-amber-950/20'
                                  : adj.action === 'INCREASE_ORDER'
                                    ? 'border-emerald-400/40 bg-emerald-50/50 dark:bg-emerald-950/20'
                                    : 'border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950'
                              }`}
                            >
                              <div className="flex items-center justify-between font-bold text-zinc-900 dark:text-zinc-100">
                                <span>{adj.label}</span>
                                <span
                                  className={
                                    adj.action === 'REDUCE_INTAKE'
                                      ? 'text-amber-600 dark:text-amber-400 font-mono'
                                      : 'text-emerald-600 dark:text-emerald-400 font-mono'
                                  }
                                >
                                  {adj.delta_pct > 0 ? `+${adj.delta_pct}%` : `${adj.delta_pct}%`}
                                </span>
                              </div>
                              <p className="text-[11px] text-zinc-600 dark:text-zinc-400 mt-1">{adj.reason}</p>
                            </div>
                          ))}
                        </div>
                      </section>
                    )}
                  </div>
                )}
              </div>
            )
          )}
        </main>
      </div>
    </div>

    {/* Top-level Overlays (rendered outside space-y-5 containers so fixed inset-0 is edge-to-edge) */}
    {plan && showWizard && (
      <SetupWizard
        initialGrid={plan.layout_grid.grid}
        initialName={plan.layout_grid.name}
        initialLocationId={locationId}
        initialShelfMeta={plan.layout_grid.shelf_meta}
        initialProfile={plan.layout_grid.profile}
        locations={locations}
        aiSurroundings={plan.ai_surroundings}
        isEditMode={plan.layout_grid.setup_complete}
        onClose={plan.layout_grid.setup_complete ? () => setShowWizard(false) : undefined}
        onComplete={(savedLocId) => {
          setShowWizard(false);
          if (savedLocId !== locationId) {
            setLocationId(savedLocId);
          } else {
            fetchPlan(undefined, false, savedLocId);
          }
        }}
      />
    )}

    <RecommendationsDrawer
      open={showAlertsDrawer}
      recommendations={recommendations}
      onClose={() => setShowAlertsDrawer(false)}
      onApply={handleApplyRecommendation}
      onDismiss={handleDismissRecommendation}
    />

    {showPhoneModal && <PhoneConnectModal onClose={() => setShowPhoneModal(false)} />}
  </>
  );
}

export default App;

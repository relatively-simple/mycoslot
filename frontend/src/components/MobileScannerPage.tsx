import React, { useEffect, useRef, useState } from 'react';
import { Html5Qrcode } from 'html5-qrcode';
import { ArrowLeft, Camera, CheckCircle2, PackageMinus, PackagePlus, ShieldAlert } from 'lucide-react';
import { ScanEvent } from '../types';
import { MycoSlotLogo } from './MycoSlotLogo';

export const MobileScannerPage: React.FC = () => {
  const [action, setAction] = useState<'RECEIVE' | 'DISPATCH'>('DISPATCH');
  const [qty, setQty] = useState<number>(12);
  const [cameraActive, setCameraActive] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [lastScanResult, setLastScanResult] = useState<{
    sku_id: string;
    sku_name: string;
    action: string;
    qty: number;
    new_stock_qty: number;
  } | null>(null);
  const [recentScans, setRecentScans] = useState<ScanEvent[]>([]);

  const scannerRef = useRef<Html5Qrcode | null>(null);
  const actionRef = useRef(action);
  const qtyRef = useRef(qty);
  const lastScanTimeRef = useRef<number>(0);

  useEffect(() => {
    actionRef.current = action;
  }, [action]);

  useEffect(() => {
    qtyRef.current = qty;
  }, [qty]);

  useEffect(() => {
    fetch('/api/qr/recent?limit=8')
      .then((r) => r.json())
      .then((d) => setRecentScans(d.recent_scans || []))
      .catch(() => {});

    return () => {
      if (scannerRef.current) {
        scannerRef.current.stop().catch(() => {});
      }
    };
  }, []);

  async function submitScan(rawCode: string) {
    const now = Date.now();
    if (now - lastScanTimeRef.current < 1800) return;
    lastScanTimeRef.current = now;

    try {
      const res = await fetch('/api/qr/scan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          sku_id: rawCode.trim(),
          action: actionRef.current,
          qty: qtyRef.current,
        }),
      });
      const json = await res.json();
      if (!res.ok) {
        setCameraError(json.detail || `Unrecognized QR code: ${rawCode}`);
        return;
      }
      setCameraError(null);
      setLastScanResult(json);
      if (json.recent_scans) setRecentScans(json.recent_scans);
    } catch {
      setCameraError('Network error communicating with MycoSlot database.');
    }
  }

  async function startCamera() {
    setCameraError(null);
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setCameraError(
        'Live phone camera requires a secure HTTPS connection (open the hosted HTTPS link on your phone).'
      );
      return;
    }
    try {
      const scanner = new Html5Qrcode('qr-reader-region');
      scannerRef.current = scanner;
      await scanner.start(
        { facingMode: 'environment' },
        { fps: 10, qrbox: { width: 220, height: 220 } },
        (decodedText) => {
          submitScan(decodedText);
        },
        () => {}
      );
      setCameraActive(true);
    } catch (err) {
      setCameraError(
        err instanceof Error
          ? `Camera unavailable (${err.message}). Ensure HTTPS & camera permissions are granted.`
          : 'Could not start rear camera. Ensure HTTPS & camera permission.'
      );
    }
  }

  async function stopCamera() {
    if (scannerRef.current) {
      await scannerRef.current.stop().catch(() => {});
      scannerRef.current = null;
    }
    setCameraActive(false);
  }

  return (
    <div className="min-h-screen w-full overflow-x-hidden bg-zinc-950 text-zinc-100 px-3 py-4 sm:px-4 max-w-md mx-auto space-y-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800 pb-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <MycoSlotLogo size={32} />
          <div className="min-w-0">
            <h1 className="text-base font-extrabold tracking-tight truncate">
              Myco<span className="text-emerald-400">Slot</span> Scanner
            </h1>
            <p className="text-xs text-zinc-400">Live Camera QR Stock Sync</p>
          </div>
        </div>
        <a
          href="/"
          className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-zinc-800 bg-zinc-900 px-2.5 py-1.5 text-xs text-zinc-300"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Dashboard
        </a>
      </div>

      {/* 2 Scan Modes: RECEIVE (+Stock) vs DISPATCH (-Stock) */}
      <div className="grid grid-cols-2 gap-2">
        <button
          type="button"
          onClick={() => setAction('RECEIVE')}
          className={`flex items-center justify-center gap-1.5 rounded-xl border py-2.5 px-2 text-xs font-bold transition min-w-0 ${
            action === 'RECEIVE'
              ? 'border-emerald-500 bg-emerald-600 text-white'
              : 'border-zinc-800 bg-zinc-900 text-zinc-400'
          }`}
        >
          <PackagePlus className="h-4 w-4 shrink-0" />
          <span className="truncate">RECEIVE (+Stock)</span>
        </button>
        <button
          type="button"
          onClick={() => setAction('DISPATCH')}
          className={`flex items-center justify-center gap-1.5 rounded-xl border py-2.5 px-2 text-xs font-bold transition min-w-0 ${
            action === 'DISPATCH'
              ? 'border-amber-500 bg-amber-600 text-white'
              : 'border-zinc-800 bg-zinc-900 text-zinc-400'
          }`}
        >
          <PackageMinus className="h-4 w-4 shrink-0" />
          <span className="truncate">DISPATCH (-Stock)</span>
        </button>
      </div>

      {/* Quantity per scan */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-zinc-800 bg-zinc-900 px-3 py-2 text-xs">
        <span className="text-zinc-400 font-medium">Units / scan:</span>
        <div className="flex gap-1.5 shrink-0">
          {[1, 6, 12, 24].map((q) => (
            <button
              key={q}
              type="button"
              onClick={() => setQty(q)}
              className={`rounded-md px-2.5 py-1 font-mono font-bold ${
                qty === q ? 'bg-emerald-600 text-white' : 'bg-zinc-800 text-zinc-300'
              }`}
            >
              {q}
            </button>
          ))}
        </div>
      </div>

      {/* Live Camera Scanner Viewport */}
      <div className="rounded-xl border border-zinc-800 bg-zinc-900 p-3 space-y-3">
        <div
          id="qr-reader-region"
          className="w-full min-h-[230px] rounded-lg bg-zinc-950 overflow-hidden flex items-center justify-center text-xs text-zinc-500"
        >
          {!cameraActive && 'Camera standby — tap Start Live Camera below'}
        </div>

        {!cameraActive ? (
          <button
            type="button"
            onClick={startCamera}
            className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-600 py-3 text-sm font-bold text-white hover:bg-emerald-500"
          >
            <Camera className="h-4 w-4" />
            Start Live Camera Scanner
          </button>
        ) : (
          <button
            type="button"
            onClick={stopCamera}
            className="w-full rounded-xl border border-zinc-700 bg-zinc-800 py-2.5 text-xs font-semibold text-zinc-200"
          >
            Stop Camera
          </button>
        )}

        {cameraError && (
          <div className="rounded-lg border border-amber-500/40 bg-amber-950/40 p-2.5 text-xs text-amber-200 flex items-start gap-2">
            <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{cameraError}</span>
          </div>
        )}
      </div>

      {/* Confirmation Toast */}
      {lastScanResult && (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/40 p-3 text-xs space-y-1">
          <div className="flex items-center gap-1.5 font-bold text-emerald-300">
            <CheckCircle2 className="h-4 w-4" />
            Saved to SQLite Database
          </div>
          <div className="text-zinc-100 font-semibold">
            {lastScanResult.sku_name} ({lastScanResult.sku_id})
          </div>
          <div className="font-mono text-zinc-300">
            {lastScanResult.action} {lastScanResult.qty} u &rarr; New Live Stock:{' '}
            <strong>{lastScanResult.new_stock_qty}</strong>
          </div>
        </div>
      )}

      {/* Recent Database Scans */}
      <div className="rounded-xl border border-zinc-800 bg-zinc-900 p-3 space-y-2">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
          Recent Floor Scans
        </div>
        {recentScans.length === 0 ? (
          <p className="text-xs text-zinc-500">No scans recorded yet.</p>
        ) : (
          <div className="space-y-1.5">
            {recentScans.slice(0, 6).map((sc) => (
              <div
                key={sc.id}
                className="flex items-center justify-between rounded-lg bg-zinc-950 px-2.5 py-1.5 text-xs border border-zinc-800"
              >
                <div className="truncate pr-2">
                  <span className="font-semibold text-zinc-200">{sc.sku_name}</span>
                  <div className="font-mono text-[10px] text-zinc-500">{sc.sku_id}</div>
                </div>
                <span
                  className={`font-mono font-bold shrink-0 ${
                    sc.action === 'RECEIVE' ? 'text-emerald-400' : 'text-amber-400'
                  }`}
                >
                  {sc.action === 'RECEIVE' ? '+' : '-'}{sc.qty} ({sc.new_stock_qty})
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};

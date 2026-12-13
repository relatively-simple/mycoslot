import React, { useEffect, useRef, useState } from 'react';
import { Html5Qrcode } from 'html5-qrcode';
import { ArrowLeft, Camera, CheckCircle2, Keyboard, PackageMinus, PackagePlus, ShieldAlert } from 'lucide-react';
import { ScanEvent } from '../types';
import { MycoSlotLogo } from './MycoSlotLogo';

export const MobileScannerPage: React.FC = () => {
  const [action, setAction] = useState<'RECEIVE' | 'DISPATCH'>('DISPATCH');
  const [qty, setQty] = useState<number>(12);
  const [cameraActive, setCameraActive] = useState(false);
  const [cameraStarting, setCameraStarting] = useState(false);
  const [manualCode, setManualCode] = useState('');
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
  const lastScannedCodeRef = useRef<string>('');
  const inFlightRef = useRef<boolean>(false);

  useEffect(() => {
    actionRef.current = action;
    lastScannedCodeRef.current = '';
  }, [action]);

  useEffect(() => {
    qtyRef.current = qty;
    lastScannedCodeRef.current = '';
  }, [qty]);

  useEffect(() => {
    fetch('/api/qr/recent?limit=8')
      .then((r) => r.json())
      .then((d) => setRecentScans(d.recent_scans || []))
      .catch(() => {});

    return () => {
      if (scannerRef.current) {
        scannerRef.current
          .stop()
          .catch(() => {})
          .finally(() => {
            try {
              scannerRef.current?.clear();
            } catch {
              // ignore cleanup errors
            }
          });
      }
    };
  }, []);

  async function submitScan(rawCode: string, source: 'CAMERA' | 'MANUAL' = 'CAMERA') {
    const cleanCode = rawCode.trim();
    if (!cleanCode || inFlightRef.current) return;

    const normKey = cleanCode.toUpperCase();
    const now = Date.now();
    if (source === 'CAMERA') {
      if (now - lastScanTimeRef.current < 1500) return;
      if (normKey === lastScannedCodeRef.current && now - lastScanTimeRef.current < 5500) return;
    }

    inFlightRef.current = true;
    lastScanTimeRef.current = now;
    lastScannedCodeRef.current = normKey;
    const clientScanId = `${now}-${Math.random().toString(36).slice(2, 8)}`;

    try {
      const res = await fetch('/api/qr/scan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          sku_id: cleanCode,
          action: actionRef.current,
          qty: qtyRef.current,
          client_scan_id: clientScanId,
        }),
      });
      const json = await res.json();
      if (!res.ok) {
        setCameraError(json.detail || `Unrecognized QR code: ${cleanCode}`);
        return;
      }
      setCameraError(null);
      setLastScanResult(json);
      if (json.recent_scans) setRecentScans(json.recent_scans);
    } catch {
      setCameraError('Network error communicating with MycoSlot database.');
    } finally {
      inFlightRef.current = false;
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

    setCameraStarting(true);
    try {
      if (scannerRef.current) {
        await scannerRef.current.stop().catch(() => {});
        try {
          scannerRef.current.clear();
        } catch {
          // ignore
        }
        scannerRef.current = null;
      }

      const scanner = new Html5Qrcode('qr-reader-region', { verbose: false });
      scannerRef.current = scanner;

      const scanConfig = {
        fps: 12,
        qrbox: (vw: number, vh: number) => {
          const edge = Math.max(160, Math.floor(Math.min(vw, vh) * 0.72));
          return { width: edge, height: edge };
        },
        aspectRatio: 1.0,
      };
      const onDecode = (decodedText: string) => {
        submitScan(decodedText);
      };

      // Build ordered list of camera constraints: explicit back camera ID -> environment -> user -> first camera
      const targets: Array<string | MediaTrackConstraints> = [];
      try {
        const cams = await Html5Qrcode.getCameras();
        if (cams && cams.length > 0) {
          const rear = cams.find((c) => /back|rear|environment/i.test(c.label));
          if (rear) targets.push(rear.id);
          targets.push(cams[cams.length - 1].id);
        }
      } catch {
        // Ignore enumeration errors before permission is settled
      }
      targets.push({ facingMode: 'environment' });
      targets.push({ facingMode: 'user' });

      let started = false;
      let lastErr: unknown = null;
      for (const camTarget of targets) {
        try {
          await scanner.start(camTarget, scanConfig, onDecode, () => {});
          started = true;
          break;
        } catch (err) {
          lastErr = err;
        }
      }

      if (!started) {
        throw lastErr instanceof Error ? lastErr : new Error('No accessible camera stream found.');
      }
      setCameraActive(true);
    } catch (err) {
      setCameraError(
        err instanceof Error
          ? `Camera could not open (${err.message}). Make sure no other app is using the camera and permission is Allowed.`
          : 'Could not start camera. Check browser camera permissions.'
      );
    } finally {
      setCameraStarting(false);
    }
  }

  async function stopCamera() {
    if (scannerRef.current) {
      await scannerRef.current.stop().catch(() => {});
      try {
        scannerRef.current.clear();
      } catch {
        // ignore
      }
      scannerRef.current = null;
    }
    setCameraActive(false);
  }

  async function handleManualSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!manualCode.trim()) return;
    await submitScan(manualCode, 'MANUAL');
    setManualCode('');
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

      {/* Live Camera Scanner Viewport (React never injects children inside #qr-reader-region) */}
      <div className="rounded-xl border border-zinc-800 bg-zinc-900 p-3 space-y-3">
        <div className="relative w-full min-h-[250px] rounded-lg bg-zinc-950 overflow-hidden">
          <div id="qr-reader-region" className="w-full h-full" />
          {!cameraActive && (
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center px-4 text-center text-xs text-zinc-500">
              <Camera className="h-7 w-7 text-zinc-600 mb-2" />
              <span>{cameraStarting ? 'Opening camera...' : 'Camera standby — tap Start Live Camera below'}</span>
            </div>
          )}
        </div>

        {!cameraActive ? (
          <button
            type="button"
            disabled={cameraStarting}
            onClick={startCamera}
            className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-600 py-3 text-sm font-bold text-white hover:bg-emerald-500 disabled:opacity-60"
          >
            <Camera className="h-4 w-4" />
            {cameraStarting ? 'Starting Camera...' : 'Start Live Camera Scanner'}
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

        <form onSubmit={handleManualSubmit} className="flex gap-2">
          <div className="relative flex-1">
            <Keyboard className="h-3.5 w-3.5 text-zinc-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={manualCode}
              onChange={(e) => setManualCode(e.target.value)}
              placeholder="Or type SKU / QR code (e.g., MYCO:LK-B-3000)"
              className="w-full rounded-lg border border-zinc-800 bg-zinc-950 pl-8 pr-3 py-2 text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500 focus:outline-none"
            />
          </div>
          <button
            type="submit"
            className="rounded-lg border border-zinc-700 bg-zinc-800 px-3 py-2 text-xs font-semibold text-zinc-200 hover:bg-zinc-700"
          >
            Log
          </button>
        </form>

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

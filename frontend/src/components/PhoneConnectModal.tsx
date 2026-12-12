import React, { useEffect, useState } from 'react';
import { ExternalLink, Smartphone, X } from 'lucide-react';
import { QRCodeSVG } from 'qrcode.react';

interface Props {
  onClose: () => void;
}

interface CatalogQRItem {
  sku_id: string;
  sku_name: string;
  family: string;
  stock_qty: number;
  qr_code_value: string;
}

export const PhoneConnectModal: React.FC<Props> = ({ onClose }) => {
  const [items, setItems] = useState<CatalogQRItem[]>([]);
  const scanUrl = `${window.location.origin}/scan`;

  useEffect(() => {
    fetch('/api/qr/catalog-codes?limit=8')
      .then((r) => r.json())
      .then((d) => setItems(d.items || []))
      .catch(() => {});
  }, []);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 overflow-y-auto">
      <div className="w-full max-w-4xl rounded-2xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5 shadow-2xl space-y-4">
        <div className="flex items-center justify-between border-b border-zinc-200 dark:border-zinc-800 pb-3">
          <div className="flex items-center gap-2">
            <Smartphone className="h-4 w-4 text-emerald-500" />
            <h3 className="text-sm font-bold text-zinc-900 dark:text-zinc-100">
              Connect Phone QR Scanner &amp; Scannable Product Codes
            </h3>
          </div>
          <button onClick={onClose} className="text-zinc-400 hover:text-zinc-200">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="grid grid-cols-1 gap-5 md:grid-cols-12">
          {/* Left: Phone /scan Launcher QR */}
          <div className="md:col-span-4 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-4 flex flex-col items-center text-center space-y-3">
            <div className="text-xs font-bold uppercase tracking-wider text-emerald-600 dark:text-emerald-400">
              1. Open Scanner on Phone
            </div>
            <div className="rounded-xl bg-white p-3 border border-zinc-200">
              <QRCodeSVG value={scanUrl} size={150} />
            </div>
            <p className="text-[11px] text-zinc-500 dark:text-zinc-400">
              Scan this code on your phone (over HTTPS hosted URL for live camera access) to open{' '}
              <span className="font-mono text-zinc-800 dark:text-zinc-200">/scan</span>.
            </p>
            <a
              href="/scan"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-300 dark:border-zinc-700 px-3 py-1.5 text-xs font-semibold text-zinc-700 dark:text-zinc-200 hover:bg-zinc-100 dark:hover:bg-zinc-800"
            >
              Open /scan Page
              <ExternalLink className="h-3.5 w-3.5" />
            </a>
          </div>

          {/* Right: Live Product QR Codes */}
          <div className="md:col-span-8 space-y-2.5">
            <div className="text-xs font-bold uppercase tracking-wider text-zinc-500">
              2. Point Phone Camera at Any Product QR Code to Receive or Dispatch
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              {items.map((it) => (
                <div
                  key={it.sku_id}
                  className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-2.5 flex flex-col items-center text-center"
                >
                  <div className="rounded-lg bg-white p-1.5 border border-zinc-200">
                    <QRCodeSVG value={it.qr_code_value} size={74} />
                  </div>
                  <div className="mt-2 text-[11px] font-semibold text-zinc-900 dark:text-zinc-100 line-clamp-1">
                    {it.sku_name}
                  </div>
                  <div className="text-[10px] font-mono text-zinc-500 dark:text-zinc-400">
                    {it.sku_id} • {it.stock_qty}u
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

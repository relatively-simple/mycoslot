import React, { useEffect, useRef, useState } from 'react';
import { ChevronDown, MapPin, Search } from 'lucide-react';
import { WarehouseLocation } from '../types';

interface Props {
  value: string;
  locations: WarehouseLocation[];
  onChange: (locationId: string) => void;
  variant?: 'wizard' | 'topbar';
}

function formatLocationDisplay(locationId: string, locations: WarehouseLocation[]): string {
  const found = locations.find((l) => l.location_id === locationId);
  if (found) return found.name;
  if (locationId.startsWith('custom:')) {
    const parts = locationId.split(':');
    if (parts.length >= 4 && parts.slice(3).join(':').trim()) {
      return parts.slice(3).join(':').trim();
    }
    if (parts.length >= 3) {
      return `Custom (${parts[1]}, ${parts[2]})`;
    }
  }
  return 'Colombo / Kelaniya Distribution Centre';
}

export const LocationPicker: React.FC<Props> = ({
  value,
  locations,
  onChange,
  variant = 'wizard',
}) => {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<WarehouseLocation[]>(locations);
  const [searching, setSearching] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!query.trim()) {
      setResults(locations);
    }
  }, [locations, query]);

  useEffect(() => {
    function handleOutsideClick(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener('mousedown', handleOutsideClick);
    return () => document.removeEventListener('mousedown', handleOutsideClick);
  }, []);

  useEffect(() => {
    const q = query.trim();
    if (!open) return;
    if (q.length < 2) {
      setResults(locations);
      setSearching(false);
      return;
    }

    const timer = window.setTimeout(async () => {
      setSearching(true);
      try {
        const res = await fetch(`/api/locations/search?q=${encodeURIComponent(q)}`);
        if (res.ok) {
          const data = await res.json();
          setResults(data.locations || []);
        }
      } catch {
        // Keep current list offline
      } finally {
        setSearching(false);
      }
    }, 280);

    return () => window.clearTimeout(timer);
  }, [query, open, locations]);

  const currentLabel = formatLocationDisplay(value, locations);

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className={
          variant === 'wizard'
            ? 'w-full flex items-center justify-between gap-2 rounded-xl border border-white/15 bg-zinc-900 px-3.5 py-2.5 text-sm text-white hover:border-emerald-400/70 focus:border-emerald-400 focus:outline-none text-left'
            : 'inline-flex items-center gap-1.5 rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-900 px-2.5 py-1 text-xs font-medium text-zinc-800 dark:text-zinc-200 hover:border-emerald-500 max-w-[200px] xl:max-w-xs'
        }
      >
        <span className="flex items-center gap-1.5 min-w-0">
          {variant === 'topbar' && <MapPin className="h-3.5 w-3.5 text-emerald-500 shrink-0" />}
          <span className="truncate">{currentLabel}</span>
        </span>
        <ChevronDown className="h-3.5 w-3.5 opacity-60 shrink-0" />
      </button>

      {open && (
        <div
          className={`absolute left-0 right-0 z-50 mt-1.5 rounded-xl border shadow-2xl overflow-hidden ${
            variant === 'wizard'
              ? 'border-white/15 bg-zinc-950 text-zinc-100'
              : 'min-w-[280px] border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-950 text-zinc-900 dark:text-zinc-100'
          }`}
        >
          <div
            className={`flex items-center gap-2 px-3 py-2 border-b ${
              variant === 'wizard' ? 'border-white/10 bg-white/5' : 'border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-900'
            }`}
          >
            <Search className="h-3.5 w-3.5 text-emerald-500 shrink-0" />
            <input
              type="text"
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search any city or town (e.g., Negombo, Tokyo)..."
              className="w-full bg-transparent text-xs focus:outline-none placeholder:text-zinc-500"
            />
          </div>

          <div className="max-h-56 overflow-y-auto divide-y divide-zinc-200/60 dark:divide-zinc-800/60">
            {searching ? (
              <div className="px-3 py-3 text-xs text-zinc-400">Searching locations...</div>
            ) : results.length === 0 ? (
              <div className="px-3 py-3 text-xs text-zinc-400">
                No matching cities found. Try a nearby town or Sri Lankan district.
              </div>
            ) : (
              results.map((loc) => {
                const selected = loc.location_id === value;
                return (
                  <button
                    key={loc.location_id}
                    type="button"
                    onClick={() => {
                      onChange(loc.location_id);
                      setOpen(false);
                      setQuery('');
                    }}
                    className={`w-full px-3 py-2 text-left text-xs flex items-center justify-between gap-2 transition ${
                      selected
                        ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-300 font-semibold'
                        : variant === 'wizard'
                          ? 'hover:bg-white/5 text-zinc-200'
                          : 'hover:bg-zinc-100 dark:hover:bg-zinc-900'
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="truncate font-medium">{loc.name}</div>
                      <div className="text-[10px] text-zinc-500 truncate">{loc.region}</div>
                    </div>
                    <span className="text-[10px] font-mono text-zinc-500 shrink-0">
                      {loc.lat.toFixed(2)}, {loc.lon.toFixed(2)}
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
};

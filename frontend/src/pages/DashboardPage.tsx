import { useEffect, useState } from 'react';
import { fetchVaultStats } from '../lib/api';
import { listConnectors } from '../lib/connectors-api';
import { visiblePanels, type PanelSpan } from '../lib/panels';
import { useAppStore } from '../lib/store';

const SPAN_CLASS: Record<PanelSpan, string> = {
  1: 'lg:col-span-1',
  2: 'lg:col-span-2',
};

/**
 * The Hub.
 *
 * This page deliberately does not know what panels exist — it renders whatever
 * the registry reports as available for the currently connected sources. That
 * is the whole point of the seam: adding Notion later means writing a connector
 * and registering a panel, not editing this file.
 */
export function DashboardPage() {
  const now = new Date();
  const stamp = now.toISOString().replace('T', ' ').slice(0, 19) + ' UTC';
  const setVaultStats = useAppStore((s) => s.setVaultStats);
  const [connected, setConnected] = useState<string[]>([]);

  useEffect(() => {
    fetchVaultStats()
      .then(setVaultStats)
      .catch(() => setVaultStats(null));
  }, [setVaultStats]);

  useEffect(() => {
    let cancelled = false;
    listConnectors()
      .then((sources) => {
        if (cancelled) return;
        setConnected(sources.filter((s) => s.connected).map((s) => s.connector_id));
      })
      // A connector list we cannot fetch means core panels only, which is a
      // usable Hub — better than an empty page while the backend restarts.
      .catch(() => {
        if (!cancelled) setConnected([]);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const panels = visiblePanels(connected);

  return (
    <div className="flex-1 overflow-y-auto px-6 py-10">
      <div className="max-w-5xl mx-auto">
        <header className="mb-6">
          <div className="flex items-center justify-between">
            <h1
              className="text-lg font-semibold"
              style={{ color: 'var(--color-text)', fontFamily: 'var(--font-display)' }}
            >
              System Overview
            </h1>
            <div
              className="text-xs"
              style={{
                color: 'var(--color-text-tertiary)',
                fontFamily: 'var(--font-hud)',
                fontVariantNumeric: 'tabular-nums',
              }}
            >
              {stamp}
            </div>
          </div>
          <p className="text-sm mt-2 max-w-2xl" style={{ color: 'var(--color-text-secondary)' }}>
            Live telemetry for the on-device inference engine — power draw, token throughput,
            and local compute usage.
          </p>
        </header>

        {panels.length === 0 ? (
          <p className="text-sm" style={{ color: 'var(--color-text-tertiary)' }}>
            No panels are available yet. Connect a data source to see it here.
          </p>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {panels.map(({ id, span, Component }) => (
              <div key={id} className={SPAN_CLASS[span]}>
                <Component />
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

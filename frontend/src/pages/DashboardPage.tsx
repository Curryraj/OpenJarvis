import { useEffect, useState } from 'react';
import { motion, useReducedMotion } from 'motion/react';
import { fetchVaultStats } from '../lib/api';
import { listConnectors } from '../lib/connectors-api';
import { visiblePanels, type PanelSpan } from '../lib/panels';
import { useAppStore } from '../lib/store';

const SPAN_CLASS: Record<PanelSpan, string> = {
  1: 'lg:col-span-1',
  2: 'lg:col-span-2',
};

/** ~45ms/panel — 10 registered panels resolve inside ~600ms end to end. */
const STAGGER_STEP_S = 0.045;
const REVEAL_DURATION_S = 0.2;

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
  // SphereCanvas.tsx checks the same prefers-reduced-motion media query via a
  // raw matchMedia listener (a <canvas> render loop, not a React tree, can't
  // use a hook). This is a React tree, so motion's own equivalent hook is used
  // instead of re-implementing that listener a second time.
  const reducedMotion = useReducedMotion();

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
            {panels.map(({ id, span, Component }, index) => (
              <motion.div
                key={id}
                className={SPAN_CLASS[span]}
                initial={reducedMotion ? false : { opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={
                  reducedMotion
                    ? { duration: 0 }
                    : { duration: REVEAL_DURATION_S, delay: index * STAGGER_STEP_S, ease: 'easeOut' }
                }
              >
                <Component />
              </motion.div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

import type { ComponentType } from 'react';

/**
 * The Hub's panel registry.
 *
 * The dashboard renders whatever is registered here rather than a hardcoded
 * layout — the same idiom the backend already uses for tools, agents and
 * connectors. The point is the seam: adding a stack later (Notion, a calendar,
 * a business metric) should mean writing a connector and registering a panel,
 * never editing the dashboard. If a new source requires a change to
 * `DashboardPage`, the seam is in the wrong place.
 *
 * A panel whose source is not connected does not render, so the Hub never
 * shows dead tiles for things you have not set up.
 */

/** How many of the Hub's two desktop columns a panel occupies. */
export type PanelSpan = 1 | 2;

export interface HubPanel {
  /** Stable identifier. Registering the same id twice replaces the first. */
  id: string;
  /** Shown as the panel heading. */
  title: string;
  /**
   * Connector id this panel needs (e.g. `notion`, `gcalendar`), or `core` for
   * panels that depend only on OpenJarvis itself and are always available.
   */
  source: string;
  span: PanelSpan;
  Component: ComponentType;
  /**
   * Lower sorts first. Panels answering "what needs me?" belong at the top;
   * ambient ones can drift down. Ties keep registration order.
   */
  order?: number;
}

export const CORE_SOURCE = 'core';

const registry = new Map<string, HubPanel>();

/** Register a panel. Re-registering an id replaces it, which keeps hot module
 *  reload from stacking duplicates during development. */
export function registerPanel(panel: HubPanel): void {
  registry.set(panel.id, panel);
}

export function unregisterPanel(id: string): void {
  registry.delete(id);
}

/** Every registered panel, regardless of availability. */
export function allPanels(): HubPanel[] {
  return [...registry.values()];
}

/** Test seam — the registry is module state, so suites must be able to reset. */
export function clearPanels(): void {
  registry.clear();
}

/**
 * Panels that should render, given the currently connected sources.
 *
 * `connectedSources` is the set of connector ids reporting `connected: true`.
 * `core` panels always qualify. Sorted by `order` then registration order, so
 * a panel can claim a position without knowing what else exists.
 */
export function visiblePanels(connectedSources: Iterable<string>): HubPanel[] {
  const connected = new Set(connectedSources);
  return allPanels()
    .filter((p) => p.source === CORE_SOURCE || connected.has(p.source))
    .map((p, index) => ({ panel: p, index }))
    .sort((a, b) => {
      const byOrder = (a.panel.order ?? 0) - (b.panel.order ?? 0);
      return byOrder !== 0 ? byOrder : a.index - b.index;
    })
    .map(({ panel }) => panel);
}

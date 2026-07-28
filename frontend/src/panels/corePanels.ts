import { CostComparison } from '../components/Dashboard/CostComparison';
import { EnergyDashboard } from '../components/Dashboard/EnergyDashboard';
import { TraceDebugger } from '../components/Dashboard/TraceDebugger';
import { VaultSphere } from '../components/Dashboard/VaultSphere';
import { LiveActivityFeed } from '../components/Mission/LiveActivityFeed';
import { CORE_SOURCE, registerPanel } from '../lib/panels';

/**
 * Register the panels that ship with OpenJarvis itself.
 *
 * Called once at app start, deliberately NOT from `DashboardPage` — the Hub
 * should not know what panels exist, or the seam it depends on is fiction.
 * A panel for a new source (Notion, a calendar) registers itself the same way
 * from its own module and appears without the dashboard changing.
 *
 * `order` puts the things you act on above the things you glance at.
 */
export function registerCorePanels(): void {
  // First, because it is the panel that answers "what is happening right now".
  registerPanel({
    id: 'live-activity',
    title: 'Live activity',
    source: CORE_SOURCE,
    span: 1,
    order: 0,
    Component: LiveActivityFeed,
  });

  registerPanel({
    id: 'energy',
    title: 'Local inference',
    source: CORE_SOURCE,
    span: 1,
    order: 10,
    Component: EnergyDashboard,
  });

  registerPanel({
    id: 'cost',
    title: 'Cost vs cloud',
    source: CORE_SOURCE,
    span: 1,
    order: 20,
    Component: CostComparison,
  });

  registerPanel({
    id: 'vault',
    title: 'Knowledge base',
    source: CORE_SOURCE,
    span: 2,
    order: 30,
    Component: VaultSphere,
  });

  registerPanel({
    id: 'traces',
    title: 'Traces',
    source: CORE_SOURCE,
    span: 2,
    order: 40,
    Component: TraceDebugger,
  });
}

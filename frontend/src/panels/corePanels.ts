import { AgentUsagePanel } from '../components/Dashboard/AgentUsagePanel';
import { CostComparison } from '../components/Dashboard/CostComparison';
import { EnergyDashboard } from '../components/Dashboard/EnergyDashboard';
import { TraceDebugger } from '../components/Dashboard/TraceDebugger';
import { VaultSphere } from '../components/Dashboard/VaultSphere';
import { LiveActivityFeed } from '../components/Mission/LiveActivityFeed';
import { MissionConsole } from '../components/Mission/MissionConsole';
import { MissionRing } from '../components/Mission/MissionRing';
import { MissionTasks } from '../components/Mission/MissionTasks';
import { NeedsYou } from '../components/Mission/NeedsYou';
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
  // Before anything else: what is waiting on a human.
  registerPanel({
    id: 'needs-you',
    title: 'Needs you',
    source: CORE_SOURCE,
    span: 2,
    order: -100,
    Component: NeedsYou,
  });

  // The mission is the piece of work; everything else is context for it.
  registerPanel({
    id: 'mission-ring',
    title: 'Mission',
    source: CORE_SOURCE,
    span: 1,
    order: -10,
    Component: MissionRing,
  });

  // Beside the mission: the console you steer it from.
  registerPanel({
    id: 'mission-console',
    title: 'Mission console',
    source: CORE_SOURCE,
    span: 1,
    order: -5,
    Component: MissionConsole,
  });

  // The work the mission breaks down into.
  registerPanel({
    id: 'mission-tasks',
    title: 'Tasks',
    source: CORE_SOURCE,
    span: 2,
    order: -3,
    Component: MissionTasks,
  });

  // Then what is happening right now.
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
    id: 'agent-usage',
    title: 'Agent usage',
    source: CORE_SOURCE,
    span: 1,
    order: 25,
    Component: AgentUsagePanel,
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

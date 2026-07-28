import { useEffect, useState } from 'react';
import { fetchMission, fetchMissions, type Mission } from '../../lib/api';
import { TaskTable } from './TaskTable';

/**
 * The current mission's tasks.
 *
 * A thin wrapper so TaskTable stays reusable: the table takes an agent and an
 * optional mission rather than owning its own data source, which is what lets
 * the same component serve both the Hub and the agent detail view.
 */
export function MissionTasks() {
  const [mission, setMission] = useState<Mission | null>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    let cancelled = false;
    fetchMissions()
      .then(async (missions) => {
        const newest = missions[0];
        if (!newest) return;
        // The list endpoint omits agents; the lead comes from the detail call.
        const full = await fetchMission(newest.id).catch(() => null);
        if (!cancelled && full) setMission(full);
      })
      .catch(() => {
        /* falls through to the empty state */
      })
      .finally(() => {
        if (!cancelled) setLoaded(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const lead = mission?.agents?.[0]?.agent_id;

  if (!loaded) return null;

  if (!lead) {
    return (
      <div
        className="p-3 rounded-lg"
        style={{
          background: 'var(--color-bg-secondary)',
          border: '1px solid var(--color-border)',
        }}
      >
        <h3
          className="text-sm font-semibold mb-1"
          style={{ color: 'var(--color-text)', fontFamily: 'var(--font-display)' }}
        >
          Tasks
        </h3>
        <p className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
          Tasks appear here once a mission is running.
        </p>
      </div>
    );
  }

  return <TaskTable agentId={lead} missionId={mission?.id} />;
}

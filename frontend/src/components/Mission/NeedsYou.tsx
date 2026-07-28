import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, ShieldQuestion } from 'lucide-react';
import {
  fetchManagedAgents,
  fetchPendingApprovals,
  type ManagedAgent,
  type PendingApproval,
} from '../../lib/api';
import { ALL_AGENTS, useAgentEvents } from '../../lib/useAgentEvents';

/**
 * What needs you, before anything else.
 *
 * The difference between a hub and a monitor: a monitor shows state and leaves
 * you to interpret it; a hub tells you what is waiting on a human. Anything
 * errored, stalled, over budget, or awaiting approval surfaces here — and when
 * nothing is, it says so plainly rather than leaving a blank strip that could
 * equally mean "still loading".
 */

/** Agent states that genuinely want a person, not just a slow tick. */
const BLOCKED_STATUSES = new Set([
  'error',
  'needs_attention',
  'stalled',
  'budget_exceeded',
]);

function statusLabel(status: string): string {
  switch (status) {
    case 'error':
      return 'failed';
    case 'needs_attention':
      return 'needs attention';
    case 'budget_exceeded':
      return 'hit its budget';
    case 'stalled':
      return 'stalled';
    default:
      return status.replace('_', ' ');
  }
}

export function NeedsYou() {
  const [blocked, setBlocked] = useState<ManagedAgent[]>([]);
  const [approvals, setApprovals] = useState<PendingApproval[]>([]);
  const [loaded, setLoaded] = useState(false);

  const refresh = useCallback(() => {
    Promise.all([
      fetchManagedAgents().catch(() => [] as ManagedAgent[]),
      fetchPendingApprovals().catch(() => [] as PendingApproval[]),
    ]).then(([agents, pending]) => {
      setBlocked(agents.filter((a) => BLOCKED_STATUSES.has(a.status)));
      setApprovals(pending);
      setLoaded(true);
    });
  }, []);

  useEffect(refresh, [refresh]);

  // Re-check when a tick ends or fails, so a newly-blocked agent shows up
  // without waiting for a poll or a reload.
  useAgentEvents(ALL_AGENTS, refresh, [
    'agent_tick_end',
    'agent_tick_error',
    'agent_stall_detected',
    'agent_budget_exceeded',
  ]);

  const count = blocked.length + approvals.length;

  return (
    <div
      className="p-3 rounded-lg"
      style={{
        background: count > 0 ? 'var(--color-accent-amber-subtle)' : 'var(--color-bg-secondary)',
        border: `1px solid ${count > 0 ? 'var(--color-accent-amber)' : 'var(--color-border)'}`,
      }}
    >
      {!loaded ? (
        <p className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
          Checking…
        </p>
      ) : count === 0 ? (
        <p
          className="text-sm flex items-center gap-2"
          style={{ color: 'var(--color-text-secondary)' }}
        >
          <CheckCircle2 size={14} style={{ color: 'var(--color-success)' }} aria-hidden="true" />
          Nothing needs you right now.
        </p>
      ) : (
        <div className="flex flex-col gap-2">
          <h3
            className="text-sm font-semibold flex items-center gap-2"
            style={{ color: 'var(--color-text)', fontFamily: 'var(--font-display)' }}
          >
            <AlertTriangle
              size={14}
              style={{ color: 'var(--color-accent-amber)' }}
              aria-hidden="true"
            />
            Needs you
            <span
              style={{
                color: 'var(--color-text-tertiary)',
                fontFamily: 'var(--font-hud)',
                fontVariantNumeric: 'tabular-nums',
                fontWeight: 400,
              }}
            >
              {count}
            </span>
          </h3>

          <ul className="flex flex-col gap-1">
            {blocked.map((agent) => (
              <li key={agent.id} className="text-xs flex items-baseline gap-2">
                <span style={{ color: 'var(--color-text)' }}>{agent.name}</span>
                <span
                  style={{
                    color: 'var(--color-warning)',
                    fontFamily: 'var(--font-hud)',
                  }}
                >
                  {statusLabel(agent.status)}
                </span>
              </li>
            ))}
            {approvals.map((action) => (
              <li key={action.id} className="text-xs flex items-baseline gap-2">
                <ShieldQuestion
                  size={12}
                  style={{ color: 'var(--color-accent-amber)', flexShrink: 0 }}
                  aria-hidden="true"
                />
                <span className="truncate" style={{ color: 'var(--color-text)' }}>
                  {action.description || `Approve ${action.action_type}`}
                </span>
                <span
                  className="shrink-0"
                  style={{
                    color: 'var(--color-text-tertiary)',
                    fontFamily: 'var(--font-hud)',
                  }}
                >
                  {action.tier}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

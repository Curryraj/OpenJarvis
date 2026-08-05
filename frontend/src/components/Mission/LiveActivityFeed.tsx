import { useCallback, useEffect, useRef, useState } from 'react';
import { agentColor } from '../../lib/agentHue';
import { fetchManagedAgents } from '../../lib/api';
import { ALL_AGENTS, useAgentEvents, type AgentEvent } from '../../lib/useAgentEvents';
import { HudPanel } from '@/components/ui/hud-panel';

/**
 * What the agents are doing, right now.
 *
 * Everything Phases 1–7 built — tools binding, ticks running, calls being
 * recorded — was invisible without reading the database. This is the panel
 * that makes it visible.
 *
 * Newest first, capped, and nothing slides: a list that moves is a list you
 * cannot read. Entries fade in, and only when motion is allowed.
 */

const MAX_ENTRIES = 50;

interface FeedEntry {
  key: string;
  agentId: string;
  action: string;
  at: number;
}

/** One readable line per event. Returns null for events not worth a row. */
function describe(event: AgentEvent): { agentId: string; action: string } | null {
  const data = event.data || {};
  // Tick events carry `agent_id`; tool-call events carry `agent`.
  const agentId = String(data.agent_id || data.agent || '');
  if (!agentId) return null;

  const tool = typeof data.tool === 'string' ? data.tool : '';
  switch (event.type) {
    case 'tool_call_start':
      return { agentId, action: tool ? `calling ${tool}` : 'calling a tool' };
    case 'tool_call_end':
      return { agentId, action: tool ? `${tool} returned` : 'tool returned' };
    case 'agent_tick_start':
      return { agentId, action: 'started a turn' };
    case 'agent_tick_end':
      return { agentId, action: 'finished a turn' };
    case 'agent_tick_error':
      return { agentId, action: 'failed' };
    case 'agent_stall_detected':
      return { agentId, action: 'stalled' };
    case 'agent_budget_exceeded':
      return { agentId, action: 'hit its budget' };
    default:
      // inference_start/end fire constantly and say nothing a person acts on.
      return null;
  }
}

function relativeTime(ts: number): string {
  const secs = Math.max(0, Math.floor(Date.now() / 1000 - ts));
  if (secs < 60) return `${secs}s ago`;
  const mins = Math.floor(secs / 60);
  if (mins < 60) return `${mins}m ago`;
  return `${Math.floor(mins / 60)}h ago`;
}

export function LiveActivityFeed() {
  const [entries, setEntries] = useState<FeedEntry[]>([]);
  const [names, setNames] = useState<Record<string, string>>({});
  const [, setTick] = useState(0);
  const seq = useRef(0);

  useEffect(() => {
    let cancelled = false;
    fetchManagedAgents()
      .then((agents) => {
        if (cancelled) return;
        setNames(Object.fromEntries(agents.map((a) => [a.id, a.name])));
      })
      .catch(() => {
        // An id is a worse label than a name but still a usable one.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Relative times go stale silently; re-render on a slow interval so "2s ago"
  // does not sit there for a minute.
  useEffect(() => {
    const timer = setInterval(() => setTick((n) => n + 1), 15000);
    return () => clearInterval(timer);
  }, []);

  const onEvent = useCallback((event: AgentEvent) => {
    const described = describe(event);
    if (!described) return;
    seq.current += 1;
    const entry: FeedEntry = {
      key: `${event.timestamp}-${seq.current}`,
      agentId: described.agentId,
      action: described.action,
      at: event.timestamp,
    };
    setEntries((prev) => [entry, ...prev].slice(0, MAX_ENTRIES));
  }, []);

  useAgentEvents(ALL_AGENTS, onEvent);

  return (
    <HudPanel padding="sm" tone="default" className="h-full">
      <div className="flex items-center justify-between mb-2">
        <h3
          className="text-sm font-semibold"
          style={{ color: 'var(--color-text)', fontFamily: 'var(--font-display)' }}
        >
          Live activity
        </h3>
        <span className="flex items-center gap-1.5">
          {/* Alive pulse while entries are flowing — built, previously unused. */}
          {entries.length > 0 && <span className="hud-heartbeat" aria-hidden="true" />}
          <span
            className="text-xs"
            style={{
              color: 'var(--color-text-tertiary)',
              fontFamily: 'var(--font-hud)',
              fontVariantNumeric: 'tabular-nums',
            }}
          >
            {entries.length}
          </span>
        </span>
      </div>

      {entries.length === 0 ? (
        <p className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
          Nothing running. Activity appears here as agents work.
        </p>
      ) : (
        <ul className="flex flex-col gap-1.5">
          {entries.map((entry) => (
            <li
              key={entry.key}
              className="flex items-baseline gap-2 pl-2 motion-safe:animate-in motion-safe:fade-in"
              style={{ borderLeft: `2px solid ${agentColor(entry.agentId)}` }}
            >
              <span className="text-xs truncate" style={{ color: 'var(--color-text)' }}>
                {names[entry.agentId] || entry.agentId}
              </span>
              <span
                className="text-xs truncate flex-1"
                style={{
                  color: 'var(--color-text-secondary)',
                  fontFamily: 'var(--font-hud)',
                }}
              >
                {entry.action}
              </span>
              <span
                className="text-xs shrink-0"
                style={{
                  color: 'var(--color-text-tertiary)',
                  fontFamily: 'var(--font-hud)',
                  fontVariantNumeric: 'tabular-nums',
                }}
              >
                {relativeTime(entry.at)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </HudPanel>
  );
}

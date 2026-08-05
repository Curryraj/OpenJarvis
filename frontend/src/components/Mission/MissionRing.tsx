import { useEffect, useMemo, useState } from 'react';
import { agentColor } from '../../lib/agentHue';
import {
  fetchManagedAgents,
  fetchMission,
  fetchDelegations,
  fetchMissions,
  type Delegation,
  type ManagedAgent,
  type Mission,
} from '../../lib/api';
import { ALL_AGENTS, useAgentEvents, type AgentEvent } from '../../lib/useAgentEvents';
import { SphereCanvas } from './SphereCanvas';
import { HudPanel, HudPanelHeader } from '@/components/ui/hud-panel';

/**
 * The mission, its agents, and what is flowing between them.
 *
 * The sphere sits at the centre, with the objective over it — the two
 * reference images merged rather than one demoted to a side panel. It reacts
 * to live agent events, so a still sphere means an idle system.
 *
 * Edges are evidence. A connector is drawn only where a real
 * delegate_to_agent call exists, derived from persisted tool calls — never
 * from proximity or assumption. Agents with no delegation between them render
 * unconnected, and that absence is the honest signal.
 */

// Bumped 380 -> 420 now that MissionRing carries its own bracketed panel
// chrome instead of matching its neighbours' weight — it's the hero.
const SIZE = 420;
const SPHERE = 190;
const NODE_W = 132;
const NODE_H = 54;

/** How long a burst of activity keeps the sphere lively, in ms. */
const ENERGY_DECAY_MS = 6000;

function agentName(agents: ManagedAgent[], id: string): string {
  return agents.find((a) => a.id === id)?.name || id;
}

function nodePosition(index: number, total: number) {
  // Start at the top and go clockwise; radius leaves room for the sphere.
  const angle = (index / Math.max(1, total)) * Math.PI * 2 - Math.PI / 2;
  const radius = SIZE / 2 - NODE_H;
  return {
    x: SIZE / 2 + Math.cos(angle) * radius,
    y: SIZE / 2 + Math.sin(angle) * radius,
  };
}

export function MissionRing() {
  const [mission, setMission] = useState<Mission | null>(null);
  const [agents, setAgents] = useState<ManagedAgent[]>([]);
  const [delegations, setDelegations] = useState<Delegation[]>([]);
  const [lastActivity, setLastActivity] = useState(0);
  const [, setTick] = useState(0);

  useEffect(() => {
    let cancelled = false;
    // The list endpoint returns missions without their agents or findings —
    // only the detail endpoint includes them — so the newest mission has to be
    // re-fetched by id or the ring renders an objective with nobody on it.
    Promise.all([fetchMissions(), fetchManagedAgents()])
      .then(async ([missions, all]) => {
        if (cancelled) return;
        setAgents(all);
        const newest = missions[0];
        if (!newest) {
          setMission(null);
          return;
        }
        const full = await fetchMission(newest.id).catch(() => newest);
        if (!cancelled) setMission(full);
      })
      .catch(() => {
        if (!cancelled) setMission(null);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    fetchDelegations()
      .then((d) => {
        if (!cancelled) setDelegations(d);
      })
      // No delegations is the same as none drawn — an empty ring is honest.
      .catch(() => {
        if (!cancelled) setDelegations([]);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useAgentEvents(ALL_AGENTS, (event: AgentEvent) => {
    if (event.type === 'tool_call_start' || event.type === 'agent_tick_start') {
      setLastActivity(Date.now());
    }
    // A delegation only becomes visible once the delegating turn is stored.
    if (event.type === 'agent_tick_end') {
      fetchDelegations()
        .then(setDelegations)
        .catch(() => {
          /* keep whatever is already drawn */
        });
    }
  });

  // Energy decays on its own, so the sphere settles instead of staying lit
  // after the work stops.
  useEffect(() => {
    const timer = setInterval(() => setTick((n) => n + 1), 1000);
    return () => clearInterval(timer);
  }, []);

  const energy = useMemo(() => {
    const age = Date.now() - lastActivity;
    if (!lastActivity || age > ENERGY_DECAY_MS) return 0;
    return 1 - age / ENERGY_DECAY_MS;
  }, [lastActivity]);

  const objective = mission?.objective ?? '';
  const missionAgents = mission?.agents ?? [];

  // Only edges between two agents actually on this ring can be drawn — an
  // endpoint with nowhere to land would have to be invented a position.
  const edges = useMemo(() => {
    const onRing = new Map(missionAgents.map((a, i) => [a.agent_id, i]));
    const seen = new Set<string>();
    return delegations
      .filter((d) => {
        if (!d.to_agent_id) return false;
        if (!onRing.has(d.from_agent_id) || !onRing.has(d.to_agent_id)) return false;
        const key = `${d.from_agent_id}->${d.to_agent_id}`;
        if (seen.has(key)) return false; // newest wins; the list is newest-first
        seen.add(key);
        return true;
      })
      .map((d) => ({
        ...d,
        from: nodePosition(onRing.get(d.from_agent_id)!, missionAgents.length),
        to: nodePosition(onRing.get(d.to_agent_id!)!, missionAgents.length),
      }));
  }, [delegations, missionAgents]);

  return (
    <HudPanel padding="sm" bracketed>
      <HudPanelHeader
        icon={<span className="hud-reticle" aria-hidden="true" />}
        title="Mission"
        right={
          mission ? (
            <div
              className="text-xs flex items-center gap-2"
              style={{
                color: 'var(--color-text-tertiary)',
                fontFamily: 'var(--font-hud)',
                fontVariantNumeric: 'tabular-nums',
              }}
            >
              <span>MSN-{mission.id.slice(0, 6).toUpperCase()}</span>
              <span aria-hidden="true">·</span>
              <span>{missionAgents.length} agents</span>
              <span aria-hidden="true">·</span>
              <span>{Math.round((mission.progress ?? 0) * 100)}% complete</span>
            </div>
          ) : null
        }
      />

      <div
        className="relative mx-auto"
        style={{ width: SIZE, height: SIZE, maxWidth: '100%' }}
        role="img"
        aria-label={
          mission
            ? `Mission: ${objective}. ${missionAgents.length} agents assigned.`
            : 'No active mission'
        }
      >
        {/* Sphere sits under everything, centred. */}
        <div
          className="absolute"
          style={{
            left: (SIZE - SPHERE) / 2,
            top: (SIZE - SPHERE) / 2,
            width: SPHERE,
            height: SPHERE,
          }}
        >
          <SphereCanvas size={SPHERE} energy={energy} count={520} />
        </div>

        {/* Objective over the sphere. A radial scrim keeps it legible against
            the brightest frame rather than the average one. */}
        <div
          className="absolute inset-0 flex items-center justify-center pointer-events-none px-16"
          style={{
            background:
              'radial-gradient(circle at center, var(--color-bg-secondary) 0%, transparent 62%)',
          }}
        >
          <p
            className="text-center text-base font-semibold"
            style={{
              color: 'var(--color-text)',
              fontFamily: 'var(--font-display)',
              textWrap: 'balance',
              lineHeight: 1.25,
            }}
          >
            {objective || 'No missions yet'}
          </p>
        </div>

        {/* Delegation edges, under the nodes. Dotted, labelled with the task
            that flowed — reference 3's connectors, drawn only from evidence. */}
        {edges.length > 0 ? (
          <svg
            className="absolute inset-0 pointer-events-none"
            width={SIZE}
            height={SIZE}
            aria-hidden="true"
          >
            {edges.map((e) => {
              const midX = (e.from.x + e.to.x) / 2;
              const midY = (e.from.y + e.to.y) / 2;
              return (
                <g key={`${e.from_agent_id}-${e.to_agent_id}`}>
                  <line
                    x1={e.from.x}
                    y1={e.from.y}
                    x2={e.to.x}
                    y2={e.to.y}
                    stroke={agentColor(e.from_agent_id)}
                    strokeWidth={1}
                    strokeDasharray="3 4"
                    opacity={0.75}
                  />
                  <text
                    x={midX}
                    y={midY - 4}
                    textAnchor="middle"
                    style={{
                      fill: 'var(--color-text-tertiary)',
                      fontFamily: 'var(--font-hud)',
                      fontSize: 9,
                    }}
                  >
                    {e.task.length > 22 ? `${e.task.slice(0, 22)}…` : e.task}
                  </text>
                </g>
              );
            })}
          </svg>
        ) : null}

        {/* Agents around the ring. */}
        {missionAgents.map((assigned, index) => {
          const pos = nodePosition(index, missionAgents.length);
          const hue = agentColor(assigned.agent_id);
          return (
            <div
              key={assigned.agent_id}
              className="absolute rounded-md px-2 py-1.5"
              style={{
                left: pos.x - NODE_W / 2,
                top: pos.y - NODE_H / 2,
                width: NODE_W,
                background: 'var(--color-bg)',
                border: '1px solid var(--color-border)',
                borderLeft: `2px solid ${hue}`,
              }}
            >
              <div className="text-xs truncate" style={{ color: 'var(--color-text)' }}>
                {agentName(agents, assigned.agent_id)}
              </div>
              <div
                className="text-xs truncate"
                style={{
                  color: 'var(--color-text-tertiary)',
                  fontFamily: 'var(--font-hud)',
                }}
              >
                {assigned.role || 'assigned'}
              </div>
            </div>
          );
        })}
      </div>

      {!mission ? (
        <p className="text-xs text-center mt-2" style={{ color: 'var(--color-text-tertiary)' }}>
          Give Jarvis an objective and it will assign the agents.
        </p>
      ) : null}
    </HudPanel>
  );
}

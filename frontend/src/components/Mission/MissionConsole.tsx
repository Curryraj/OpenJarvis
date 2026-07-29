import { useCallback, useEffect, useState } from 'react';
import { SendHorizontal } from 'lucide-react';
import {
  createMission,
  fetchManagedAgents,
  fetchMission,
  fetchMissions,
  runMission,
  type ManagedAgent,
  type Mission,
} from '../../lib/api';
import { ALL_AGENTS, useAgentEvents } from '../../lib/useAgentEvents';

/**
 * Give Jarvis an objective, then watch what comes back.
 *
 * Creating and running are one action from here: a mission you have to
 * separately remember to start is a to-do list, not a console. The agent that
 * leads it is chosen explicitly rather than guessed, because "which agent"
 * changes the answer and the UI should not decide that silently.
 */

export function MissionConsole() {
  const [objective, setObjective] = useState('');
  const [agents, setAgents] = useState<ManagedAgent[]>([]);
  const [leadId, setLeadId] = useState('');
  const [mission, setMission] = useState<Mission | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchManagedAgents()
      .then((all) => {
        if (cancelled) return;
        setAgents(all);
        // Prefer the Researcher — it is the agent with the knowledge base.
        const preferred = all.find((a) => a.agent_type === 'deep_research') || all[0];
        if (preferred) setLeadId(preferred.id);
      })
      .catch(() => setError('Could not load agents.'));
    return () => {
      cancelled = true;
    };
  }, []);

  const loadNewest = useCallback(() => {
    fetchMissions()
      .then(async (missions) => {
        const newest = missions[0];
        if (!newest) return;
        setMission(await fetchMission(newest.id).catch(() => newest));
      })
      .catch(() => {
        /* the composer still works without a mission on screen */
      });
  }, []);

  useEffect(loadNewest, [loadNewest]);

  // Findings arrive while the agent works; refresh when a turn completes.
  useAgentEvents(ALL_AGENTS, loadNewest, ['agent_tick_end', 'agent_tick_error']);

  const start = useCallback(async () => {
    const text = objective.trim();
    if (!text || !leadId || busy) return;
    setBusy(true);
    setError(null);
    try {
      const created = await createMission(text, [leadId]);
      const running = await runMission(created.id);
      setMission(running);
      setObjective('');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not start the mission.');
    } finally {
      setBusy(false);
    }
  }, [objective, leadId, busy]);

  const findings = mission?.findings ?? [];

  return (
    <div
      className="p-3 rounded-lg flex flex-col gap-3 h-full"
      style={{
        background: 'var(--color-bg-secondary)',
        border: '1px solid var(--color-border)',
      }}
    >
      <h3
        className="text-sm font-semibold"
        style={{ color: 'var(--color-text)', fontFamily: 'var(--font-display)' }}
      >
        Mission console
      </h3>

      <div className="flex flex-col gap-2">
        <label className="sr-only" htmlFor="mission-objective">
          Objective
        </label>
        <textarea
          id="mission-objective"
          value={objective}
          onChange={(e) => setObjective(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              void start();
            }
          }}
          rows={2}
          placeholder="Give Jarvis an objective…"
          className="w-full text-sm rounded-md px-2 py-1.5 resize-none"
          style={{
            background: 'var(--color-input-bg)',
            border: '1px solid var(--color-input-border)',
            color: 'var(--color-text)',
          }}
        />

        <div className="flex items-center gap-2">
          <label className="sr-only" htmlFor="mission-lead">
            Lead agent
          </label>
          <select
            id="mission-lead"
            value={leadId}
            onChange={(e) => setLeadId(e.target.value)}
            className="text-xs rounded-md px-2 py-1 cursor-pointer flex-1 min-w-0"
            style={{
              background: 'var(--color-input-bg)',
              border: '1px solid var(--color-input-border)',
              color: 'var(--color-text-secondary)',
              fontFamily: 'var(--font-hud)',
            }}
          >
            {agents.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={() => void start()}
            disabled={!objective.trim() || !leadId || busy}
            className="text-xs rounded-md px-3 py-1.5 flex items-center gap-1.5 cursor-pointer transition-colors disabled:cursor-not-allowed"
            style={{
              background: objective.trim() && !busy ? 'var(--color-accent)' : 'var(--color-disabled-bg)',
              color: objective.trim() && !busy ? 'var(--color-on-accent)' : 'var(--color-text-tertiary)',
            }}
          >
            <SendHorizontal size={12} aria-hidden="true" />
            {busy ? 'Starting…' : 'Start mission'}
          </button>
        </div>

        {error ? (
          <p className="text-xs" style={{ color: 'var(--color-error)' }}>
            {error}
          </p>
        ) : null}
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto">
        {!mission ? (
          <p className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
            No missions yet. Give Jarvis an objective and it will assign the agents.
          </p>
        ) : findings.length === 0 ? (
          <p className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
            Working. Findings appear here as agents report back.
          </p>
        ) : (
          <ul className="flex flex-col gap-2">
            {findings.map((f) => (
              // Reference 3 inverts its insight cards — cream on dark, the
              // highest-contrast moment in that image. Reserved for findings,
              // which are the thing you actually stop to read.
              <li
                key={f.id}
                className="text-xs rounded-md p-2"
                style={{
                  background: 'var(--color-insight-bg)',
                  color: 'var(--color-insight-text)',
                  border: '1px solid transparent',
                }}
              >
                {f.content}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

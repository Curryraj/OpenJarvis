import { useState, useEffect, useCallback } from 'react';
import { Users } from 'lucide-react';
import { fetchAgentUsage, type AgentUsageStat } from '../../lib/api';

/** "$0.00" reads like a tracking failure, not an honest free-tier result —
 *  render a plain label instead whenever there is no real cost to show. */
export function formatAgentCost(cost: number): string {
  return cost > 0 ? `$${cost.toFixed(4)}` : 'local/free';
}

export function formatTokenCount(n: number): string {
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(1) + 'M';
  if (n >= 1_000) return (n / 1_000).toFixed(1) + 'K';
  return String(n);
}

export function AgentUsagePanel() {
  const [agents, setAgents] = useState<AgentUsageStat[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const fetchData = useCallback(async () => {
    try {
      const data = await fetchAgentUsage();
      setAgents(data.agents ?? []);
      setError(null);
    } catch {
      setError('Cannot connect to server');
    }
  }, []);

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, 5000);
    return () => clearInterval(interval);
  }, [fetchData]);

  if (error || !agents) {
    return (
      <div className="hud-panel p-6">
        <h3 className="hud-label flex items-center gap-2 mb-4">
          <Users size={12} style={{ color: 'var(--color-accent)' }} />
          Agent Usage
        </h3>
        <div className="h-48 flex items-center justify-center text-sm" style={{ color: 'var(--color-text-tertiary)' }}>
          <span className="hud-mono">{error || 'awaiting telemetry stream…'}</span>
        </div>
      </div>
    );
  }

  if (agents.length === 0) {
    return (
      <div className="hud-panel p-6">
        <h3 className="hud-label flex items-center gap-2 mb-4">
          <Users size={12} style={{ color: 'var(--color-accent)' }} />
          Agent Usage
        </h3>
        <div className="h-48 flex items-center justify-center text-sm" style={{ color: 'var(--color-text-tertiary)' }}>
          <span className="hud-mono">no attributed calls yet…</span>
        </div>
      </div>
    );
  }

  return (
    <div className="hud-panel p-6">
      <h3 className="hud-label flex items-center gap-2 mb-4">
        <Users size={12} style={{ color: 'var(--color-accent)' }} />
        Agent Usage
      </h3>

      <div className="overflow-x-auto">
        <table className="w-full text-sm" style={{ borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ borderBottom: '1px solid var(--color-border)' }}>
              <th className="hud-label text-left pb-2" style={{ fontSize: '0.625rem' }}>Agent</th>
              <th className="hud-label text-right pb-2" style={{ fontSize: '0.625rem' }}>Requests</th>
              <th className="hud-label text-right pb-2" style={{ fontSize: '0.625rem' }}>Tokens</th>
              <th className="hud-label text-right pb-2" style={{ fontSize: '0.625rem' }}>Cost</th>
            </tr>
          </thead>
          <tbody>
            {agents.map((a) => (
              <tr key={a.agent} style={{ borderBottom: '1px solid var(--color-border)' }}>
                <td className="py-2 truncate" style={{ color: 'var(--color-text)' }}>{a.agent}</td>
                <td className="py-2 text-right hud-mono" style={{ color: 'var(--color-text-secondary)' }}>
                  {a.call_count}
                </td>
                <td className="py-2 text-right hud-mono" style={{ color: 'var(--color-text-secondary)' }}>
                  {formatTokenCount(a.total_tokens)}
                </td>
                <td
                  className="py-2 text-right hud-mono"
                  style={{ color: a.total_cost > 0 ? 'var(--color-text)' : 'var(--color-text-tertiary)' }}
                >
                  {formatAgentCost(a.total_cost)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

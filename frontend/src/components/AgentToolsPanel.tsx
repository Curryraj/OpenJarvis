import { useEffect, useState } from 'react';
import { AlertTriangle, Wrench } from 'lucide-react';
import { fetchAgentTools, type AgentToolReport, type BoundToolSource } from '../lib/api';

/**
 * What an agent actually holds, versus what its config asked for.
 *
 * The config list alone is misleading: the agent type and MCP add tools the
 * config never mentions, and names that match nothing in the registry are
 * dropped silently. Showing only `config.tools` is how a research agent came
 * to look like it had web search while holding none of it.
 */

const SOURCE_LABEL: Record<BoundToolSource, string> = {
  config: 'from config',
  agent_type: 'from agent type',
  mcp: 'from MCP',
};

const SOURCE_ORDER: BoundToolSource[] = ['config', 'agent_type', 'mcp'];

export function AgentToolsPanel({ agentId }: { agentId: string }) {
  const [report, setReport] = useState<AgentToolReport | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setReport(null);
    setError(null);
    fetchAgentTools(agentId)
      .then((r) => {
        if (!cancelled) setReport(r);
      })
      .catch(() => {
        if (!cancelled) setError('Could not read this agent’s tools.');
      });
    return () => {
      cancelled = true;
    };
  }, [agentId]);

  if (error) {
    return (
      <div
        className="p-3 rounded-lg text-sm"
        style={{
          background: 'var(--color-bg-secondary)',
          border: '1px solid var(--color-border)',
          color: 'var(--color-text-secondary)',
        }}
      >
        {error}
      </div>
    );
  }

  if (!report) {
    return (
      <div
        className="p-3 rounded-lg text-sm"
        style={{
          background: 'var(--color-bg-secondary)',
          border: '1px solid var(--color-border)',
          color: 'var(--color-text-tertiary)',
        }}
      >
        Reading tools…
      </div>
    );
  }

  const { counts, bound, unresolved, channels, last_tool_call: lastCall } = report;

  return (
    <div
      className="p-3 rounded-lg"
      style={{ background: 'var(--color-bg-secondary)', border: '1px solid var(--color-border)' }}
    >
      <div className="flex items-center justify-between mb-2 gap-3 flex-wrap">
        <h3 className="text-sm font-semibold flex items-center gap-1.5" style={{ color: 'var(--color-text)' }}>
          <Wrench size={14} />
          Tools
        </h3>
        <span
          className="text-xs font-mono"
          style={{ color: 'var(--color-text-tertiary)', fontVariantNumeric: 'tabular-nums' }}
        >
          {counts.bound} bound · {counts.configured} configured
        </span>
      </div>

      {unresolved.length > 0 && (
        <div
          className="flex items-start gap-2 p-2 mb-2 rounded-md text-xs"
          style={{
            background: 'var(--color-accent-amber-subtle)',
            border: '1px solid var(--color-accent-amber)',
            color: 'var(--color-text-secondary)',
          }}
        >
          <AlertTriangle
            size={14}
            style={{ color: 'var(--color-accent-amber)', flexShrink: 0, marginTop: 1 }}
          />
          <div>
            <strong style={{ color: 'var(--color-text)' }}>
              {unresolved.length} configured {unresolved.length === 1 ? 'tool is' : 'tools are'} not
              available
            </strong>{' '}
            — no tool by {unresolved.length === 1 ? 'this name' : 'these names'} is registered, so it
            never reaches the agent:{' '}
            <span className="font-mono">{unresolved.join(', ')}</span>
          </div>
        </div>
      )}

      {bound.length === 0 ? (
        <p className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
          This agent holds no tools.
        </p>
      ) : (
        <div className="flex flex-col gap-2">
          {SOURCE_ORDER.map((source) => {
            const group = bound.filter((t) => t.source === source);
            if (group.length === 0) return null;
            return (
              <div key={source}>
                <div
                  className="text-xs mb-1"
                  style={{ color: 'var(--color-text-tertiary)', letterSpacing: '0.04em' }}
                >
                  {SOURCE_LABEL[source]} ({group.length})
                </div>
                <div className="flex flex-wrap gap-1">
                  {group.map((t) => (
                    <span
                      key={t.name}
                      className="px-1.5 py-0.5 rounded text-xs font-mono"
                      style={{
                        background: 'var(--color-bg)',
                        border: '1px solid var(--color-border-subtle)',
                        color: 'var(--color-text-secondary)',
                      }}
                    >
                      {t.name}
                    </span>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {channels.length > 0 && (
        <p className="text-xs mt-2" style={{ color: 'var(--color-text-tertiary)' }}>
          Channels (reached via <span className="font-mono">channel_send</span>, not called
          directly): <span className="font-mono">{channels.join(', ')}</span>
        </p>
      )}

      <div className="mt-2 pt-2" style={{ borderTop: '1px solid var(--color-border)' }}>
        <span className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
          {lastCall?.content ? (
            <>Last tool call: <span className="font-mono">{lastCall.content}</span></>
          ) : (
            'No tool call recorded yet.'
          )}
        </span>
      </div>
    </div>
  );
}

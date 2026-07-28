import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  BarChart3,
  Check,
  CircleDot,
  FileText,
  LoaderCircle,
  Minus,
  Plus,
} from 'lucide-react';
import { fetchAgentTasks, updateAgentTask, type AgentTask } from '../../lib/api';

/**
 * The task table, in reference 1's row language.
 *
 * Mono ids dimmer than the title they label, sub-rows indented and unnumbered,
 * status as icon-plus-word, priority as an icon rather than a word, hairline
 * separators and no zebra striping. Filters are chips: solid when applied,
 * dashed outline when unset, so an empty filter reads as an invitation rather
 * than a control that failed to load.
 *
 * Reused in two places, which is why it takes an agent and an optional
 * mission rather than owning its own data source.
 */

/** The vocabulary agent_tasks actually uses — "active", not "in_progress". */
type StatusKey = AgentTask['status'];

const STATUS_META: Record<StatusKey, { icon: typeof Check; label: string; color: string }> = {
  completed: { icon: Check, label: 'Completed', color: 'var(--color-success)' },
  active: { icon: LoaderCircle, label: 'In progress', color: 'var(--color-warning)' },
  pending: { icon: CircleDot, label: 'To do', color: 'var(--color-text-tertiary)' },
  failed: { icon: AlertTriangle, label: 'Failed', color: 'var(--color-error)' },
};

function statusMeta(status: string) {
  return STATUS_META[status as StatusKey] ?? STATUS_META.pending;
}

/** Priority reads as an icon: three bars for high, one for low. */
const PRIORITY_META: Record<string, { icon: typeof BarChart3; color: string }> = {
  high: { icon: AlertTriangle, color: 'var(--color-error)' },
  medium: { icon: BarChart3, color: 'var(--color-text-tertiary)' },
  low: { icon: Minus, color: 'var(--color-text-tertiary)' },
};

const STATUS_FILTERS: { key: string; label: string }[] = [
  { key: 'pending', label: 'To do' },
  { key: 'active', label: 'In progress' },
  { key: 'completed', label: 'Completed' },
];

export interface TaskTableProps {
  agentId: string;
  missionId?: string;
}

export function TaskTable({ agentId, missionId }: TaskTableProps) {
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const [statusFilter, setStatusFilter] = useState<string | null>(null);
  const [priorityFilter, setPriorityFilter] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(() => {
    fetchAgentTasks(agentId, { missionId })
      .then(setTasks)
      .catch(() => setTasks([]))
      .finally(() => setLoaded(true));
  }, [agentId, missionId]);

  useEffect(load, [load]);

  const toggle = useCallback(
    async (task: AgentTask) => {
      const next = task.status === 'completed' ? 'pending' : 'completed';
      // Optimistic: a checkbox that waits for a round trip feels broken.
      setTasks((prev) =>
        prev.map((t) => (t.id === task.id ? { ...t, status: next } : t)),
      );
      try {
        await updateAgentTask(agentId, task.id, { status: next });
      } catch {
        load();
      }
    },
    [agentId, load],
  );

  const { parents, childrenOf } = useMemo(() => {
    const matches = (t: AgentTask) =>
      (!statusFilter || t.status === statusFilter) &&
      (!priorityFilter || t.priority === priorityFilter);

    const byParent = new Map<string, AgentTask[]>();
    for (const t of tasks) {
      if (t.parent_id) {
        const list = byParent.get(t.parent_id) ?? [];
        list.push(t);
        byParent.set(t.parent_id, list);
      }
    }
    // Oldest first reads as a plan; the API returns newest first.
    const top = tasks
      .filter((t) => !t.parent_id && matches(t))
      .sort((a, b) => a.created_at - b.created_at);
    return { parents: top, childrenOf: byParent };
  }, [tasks, statusFilter, priorityFilter]);

  const hasFilter = Boolean(statusFilter || priorityFilter);

  return (
    <div
      className="p-3 rounded-lg"
      style={{
        background: 'var(--color-bg-secondary)',
        border: '1px solid var(--color-border)',
      }}
    >
      <div className="flex items-center justify-between mb-2 gap-2 flex-wrap">
        <h3
          className="text-sm font-semibold"
          style={{ color: 'var(--color-text)', fontFamily: 'var(--font-display)' }}
        >
          Tasks
        </h3>
        <div className="flex items-center gap-1.5 flex-wrap">
          <FilterChip
            label="Status"
            value={STATUS_FILTERS.find((f) => f.key === statusFilter)?.label}
            onCycle={() => {
              const i = STATUS_FILTERS.findIndex((f) => f.key === statusFilter);
              setStatusFilter(i + 1 >= STATUS_FILTERS.length ? null : STATUS_FILTERS[i + 1].key);
            }}
          />
          <FilterChip
            label="Priority"
            value={priorityFilter ?? undefined}
            onCycle={() => {
              const order = ['high', 'medium', 'low'];
              const i = order.indexOf(priorityFilter ?? '');
              setPriorityFilter(i + 1 >= order.length ? null : order[i + 1]);
            }}
          />
          {hasFilter ? (
            <button
              type="button"
              onClick={() => {
                setStatusFilter(null);
                setPriorityFilter(null);
              }}
              className="text-xs cursor-pointer"
              style={{ color: 'var(--color-text-secondary)' }}
            >
              Clear filter
            </button>
          ) : null}
        </div>
      </div>

      {!loaded ? (
        <p className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
          Loading tasks…
        </p>
      ) : parents.length === 0 ? (
        <p className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
          {tasks.length === 0
            ? 'No tasks yet. Agents create them as they work.'
            : 'No tasks match this filter.'}
        </p>
      ) : (
        <ul>
          {parents.map((task) => (
            <li key={task.id}>
              <TaskRow task={task} onToggle={toggle} />
              {(childrenOf.get(task.id) ?? []).map((child) => (
                <TaskRow key={child.id} task={child} onToggle={toggle} isChild />
              ))}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function FilterChip({
  label,
  value,
  onCycle,
}: {
  label: string;
  value?: string;
  onCycle: () => void;
}) {
  const applied = Boolean(value);
  return (
    <button
      type="button"
      onClick={onCycle}
      className="text-xs rounded-md px-2 py-0.5 flex items-center gap-1 cursor-pointer transition-colors"
      style={{
        // Dashed when unset: it reads as "add a filter", not a broken control.
        border: applied
          ? '1px solid var(--color-accent)'
          : '1px dashed var(--color-border)',
        background: applied ? 'var(--color-accent-subtle)' : 'transparent',
        color: applied ? 'var(--color-accent)' : 'var(--color-text-tertiary)',
        fontFamily: 'var(--font-hud)',
      }}
    >
      {!applied ? <Plus size={10} aria-hidden="true" /> : null}
      {applied ? `${label}: ${value}` : label}
    </button>
  );
}

function TaskRow({
  task,
  onToggle,
  isChild = false,
}: {
  task: AgentTask;
  onToggle: (task: AgentTask) => void;
  isChild?: boolean;
}) {
  const meta = statusMeta(task.status);
  const StatusIcon = meta.icon;
  const priority = PRIORITY_META[task.priority] ?? PRIORITY_META.medium;
  const PriorityIcon = priority.icon;
  const done = task.status === 'completed';
  const findingCount = Array.isArray(task.findings) ? task.findings.length : 0;

  return (
    <div
      className="flex items-center gap-2 py-1.5"
      style={{
        borderTop: '1px solid var(--color-border-subtle)',
        paddingLeft: isChild ? 26 : 0,
      }}
    >
      <button
        type="button"
        onClick={() => onToggle(task)}
        aria-label={done ? `Mark ${task.description} as to do` : `Complete ${task.description}`}
        className="shrink-0 rounded cursor-pointer flex items-center justify-center"
        style={{
          width: 15,
          height: 15,
          border: `1px solid ${done ? 'var(--color-success)' : 'var(--color-border)'}`,
          background: done ? 'var(--color-success)' : 'transparent',
        }}
      >
        {done ? <Check size={10} style={{ color: 'var(--color-on-accent)' }} /> : null}
      </button>

      {!isChild ? (
        <span
          className="text-xs shrink-0"
          style={{
            color: 'var(--color-text-tertiary)',
            fontFamily: 'var(--font-hud)',
            fontVariantNumeric: 'tabular-nums',
          }}
        >
          TSK-{task.seq ?? '—'}
        </span>
      ) : null}

      <span
        className="text-xs flex-1 truncate"
        style={{
          color: 'var(--color-text)',
          textDecoration: done ? 'line-through' : undefined,
        }}
      >
        {task.description}
      </span>

      {findingCount > 0 ? (
        <span
          className="text-xs shrink-0 flex items-center gap-0.5"
          style={{ color: 'var(--color-text-tertiary)', fontFamily: 'var(--font-hud)' }}
        >
          <FileText size={10} aria-hidden="true" />
          {findingCount}
        </span>
      ) : null}

      <span
        className="text-xs shrink-0 flex items-center gap-1"
        style={{ color: meta.color, fontFamily: 'var(--font-hud)' }}
      >
        <StatusIcon
          size={11}
          className={task.status === 'active' ? 'motion-safe:animate-spin' : undefined}
          style={task.status === 'active' ? { animationDuration: '2s' } : undefined}
          aria-hidden="true"
        />
        {meta.label}
      </span>

      <PriorityIcon
        size={11}
        style={{ color: priority.color, flexShrink: 0 }}
        aria-label={`Priority: ${task.priority}`}
      />
    </div>
  );
}

/**
 * The trace shape as the server actually sends it.
 *
 * `TraceStep` in `src/openjarvis/core/types.py` is the canonical definition —
 * `duration_seconds`, `input`, `output`, `metadata` — and `traces/store.py`
 * persists those same names as SQLite columns. Both Trace Debugger panels had
 * independently invented a `duration_ms` / `data` shape instead, so every row
 * read "NaNms" and selecting a trace threw out of `Object.entries(step.data)`.
 *
 * Keep this module the single place that knows the wire format: the panels
 * render, this converts.
 */

export interface TraceStep {
  step_type: string;
  timestamp: number;
  duration_seconds: number;
  input?: Record<string, unknown>;
  output?: Record<string, unknown>;
  metadata?: Record<string, unknown>;
}

export interface Trace {
  id: string;
  query: string;
  created_at: string;
  steps: TraceStep[];
  /** Computed server-side; present on /v1/traces summaries. */
  duration_ms?: number;
  agent?: string;
  model?: string;
  result?: string;
}

/** A step's duration in milliseconds, 0 when the server sent none. */
export function stepDurationMs(step: TraceStep): number {
  const seconds = step?.duration_seconds;
  return typeof seconds === 'number' && Number.isFinite(seconds) ? seconds * 1000 : 0;
}

/**
 * Total wall time for a trace, in milliseconds.
 *
 * Prefers the steps because they are what the detail view itemises; falls back
 * to the server's own `duration_ms` when a summary arrives without them.
 */
export function traceTotalMs(trace: Trace): number {
  if (!Array.isArray(trace?.steps)) {
    const total = trace?.duration_ms;
    return typeof total === 'number' && Number.isFinite(total) ? total : 0;
  }
  return trace.steps.reduce((sum, step) => sum + stepDurationMs(step), 0);
}

const DISPLAY_SECTIONS = ['input', 'output', 'metadata'] as const;

/**
 * The step's populated sections, ready to render as label/value rows.
 *
 * Empty sections are dropped so the detail view shows nothing rather than
 * three blank rows, and a step missing them entirely is not an error.
 */
export function stepFields(step: TraceStep): Array<[string, unknown]> {
  return DISPLAY_SECTIONS.filter((name) => {
    const section = step?.[name];
    return section != null && typeof section === 'object' && Object.keys(section).length > 0;
  }).map((name) => [name, step[name]] as [string, unknown]);
}

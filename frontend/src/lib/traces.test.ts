import { describe, expect, it } from 'vitest';

import { stepDurationMs, stepFields, traceTotalMs, type Trace, type TraceStep } from './traces';

// These lock the panel to the server's actual trace shape. `TraceStep` in
// src/openjarvis/core/types.py carries `duration_seconds`, `input`, `output`
// and `metadata` — and those are the SQLite column names too — but the Hub's
// Trace Debugger was written against an invented `duration_ms` / `data` shape.
// The result was "NaNms" on every row and a crash into the ErrorBoundary the
// moment a trace was selected. A payload straight from GET /v1/traces is the
// only fixture worth testing against.

function step(over: Partial<TraceStep> = {}): TraceStep {
  return {
    step_type: 'respond',
    timestamp: 1785305879.514207,
    duration_seconds: 0.0010073184967041016,
    input: {},
    output: { content: 'Hello world' },
    metadata: {},
    ...over,
  };
}

describe('stepDurationMs', () => {
  it('converts the server seconds field to milliseconds', () => {
    expect(stepDurationMs(step({ duration_seconds: 1.5 }))).toBe(1500);
  });

  it('reads a sub-millisecond step without returning NaN', () => {
    expect(stepDurationMs(step())).toBeCloseTo(1.0073, 3);
  });

  it('treats a missing duration as zero rather than NaN', () => {
    // A step persisted before the column existed must not poison a sum.
    expect(stepDurationMs(step({ duration_seconds: undefined as never }))).toBe(0);
  });
});

describe('traceTotalMs', () => {
  function trace(over: Partial<Trace> = {}): Trace {
    return {
      id: 'fca4add308fb428e',
      query: 'who are you?',
      created_at: '2026-07-29T06:17:59.513200+00:00',
      steps: [step()],
      ...over,
    };
  }

  it('sums the steps in milliseconds', () => {
    const t = trace({ steps: [step({ duration_seconds: 0.25 }), step({ duration_seconds: 0.5 })] });
    expect(traceTotalMs(t)).toBe(750);
  });

  it('never returns NaN when a step is missing its duration', () => {
    // The bug this file exists for: one bad member made the whole sum NaN.
    const t = trace({ steps: [step({ duration_seconds: undefined as never }), step({ duration_seconds: 2 })] });
    expect(traceTotalMs(t)).toBe(2000);
  });

  it('returns 0 for a trace with no steps', () => {
    expect(traceTotalMs(trace({ steps: [] }))).toBe(0);
  });

  it('falls back to the server-computed duration_ms when steps are absent', () => {
    // /v1/traces already computes duration_ms on the trace itself; a summary
    // that omits steps should still show a number.
    expect(traceTotalMs(trace({ steps: undefined as never, duration_ms: 42 }))).toBe(42);
  });
});

describe('stepFields', () => {
  it('exposes input, output and metadata as displayable entries', () => {
    const fields = stepFields(step({ input: { prompt: 'hi' }, output: { content: 'Hello world' } }));
    expect(Object.fromEntries(fields)).toEqual({
      input: { prompt: 'hi' },
      output: { content: 'Hello world' },
    });
  });

  it('omits empty and null sections rather than rendering blank rows', () => {
    expect(stepFields(step({ input: {}, output: {}, metadata: {} }))).toEqual([]);
  });

  it('does not throw when the step carries no fields at all', () => {
    // This is the exact crash: Object.entries(undefined) in StepDetail.
    const bare = { step_type: 'respond', timestamp: 0, duration_seconds: 0 } as TraceStep;
    expect(() => stepFields(bare)).not.toThrow();
    expect(stepFields(bare)).toEqual([]);
  });
});

import { describe, expect, it } from 'vitest';

import { agentColor, agentHueDegrees } from './agentHue';

// Agent identity hues are bright (reference 3), which only works if they stay
// clear of the magenta UI accent — otherwise "this agent" and "this control"
// read as the same statement.

const REAL_AGENT_IDS = [
  '1183a1b037e7', // Researcher
  'a24505bf7666', // second-brain
  'be746e57b0b8', // Claude
  'be6392abea31',
  'c1d2e3f4a5b6',
  'd4e5f6a7b8c9',
  'e5f6a7b8c9d0',
];

describe('agentHueDegrees', () => {
  it('is stable for the same id', () => {
    expect(agentHueDegrees('1183a1b037e7')).toBe(agentHueDegrees('1183a1b037e7'));
  });

  it('stays inside the colour wheel', () => {
    for (const id of REAL_AGENT_IDS) {
      const hue = agentHueDegrees(id);
      expect(hue).toBeGreaterThanOrEqual(0);
      expect(hue).toBeLessThan(360);
    }
  });

  it('never lands in the magenta accent band', () => {
    // Sample far more widely than the real roster so the guarantee holds for
    // any future agent, not just the seven that exist today.
    for (let i = 0; i < 2000; i += 1) {
      const hue = agentHueDegrees(`agent-${i}`);
      expect(hue < 280 || hue >= 330).toBe(true);
    }
  });

  it('gives different agents different hues', () => {
    const hues = new Set(REAL_AGENT_IDS.map(agentHueDegrees));
    expect(hues.size).toBeGreaterThan(1);
  });
});

describe('agentColor', () => {
  it('returns a bright hsl colour', () => {
    expect(agentColor('1183a1b037e7')).toMatch(/^hsl\(\d+ 72% 60%\)$/);
  });
});

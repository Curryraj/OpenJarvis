import { describe, expect, it } from 'vitest';

import { formatAgentCost, formatTokenCount } from './AgentUsagePanel';

// No React Testing Library / jsdom is wired into this project yet (checked:
// no other Dashboard component has a test file, and package.json has neither
// dependency), so this covers the actual branching logic the spec calls out
// — zero cost vs. nonzero cost — as a pure function rather than adding new
// test infra just for one panel.

describe('formatAgentCost', () => {
  it('shows a plain label instead of "$0.00" when cost is zero', () => {
    // A literal $0.00 reads like a tracking failure; free-tier engines
    // (FreeLLMAPI) legitimately have zero cost_usd for every row.
    expect(formatAgentCost(0)).toBe('local/free');
  });

  it('formats a nonzero cost as a dollar figure', () => {
    expect(formatAgentCost(0.0042)).toBe('$0.0042');
  });

  it('treats a negative cost the same as zero (defensive)', () => {
    expect(formatAgentCost(-1)).toBe('local/free');
  });
});

describe('formatTokenCount', () => {
  it('leaves small counts as-is', () => {
    expect(formatTokenCount(742)).toBe('742');
  });

  it('abbreviates thousands', () => {
    expect(formatTokenCount(15230)).toBe('15.2K');
  });

  it('abbreviates millions', () => {
    expect(formatTokenCount(2_400_000)).toBe('2.4M');
  });
});

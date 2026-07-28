/**
 * A stable identity colour per agent.
 *
 * Reference 3 gives each agent a bright tile so you can track it across the
 * ring and the feed, and that is the direction chosen for the Hub. Two rules
 * make it safe alongside the existing palette:
 *
 * 1. The magenta accent's neighbourhood is skipped. Magenta is the UI's accent
 *    and is never issued to an agent, or "this agent" and "this control" would
 *    look like the same statement.
 * 2. Status keeps its own colours (success / warning / error) and rides on
 *    icon shape as well, so a bright agent hue nearby cannot be misread as a
 *    state. An agent hue is never applied to the same element as a status.
 *
 * Derived from the id rather than assigned from a list, so an eighth agent
 * gets a colour without anyone maintaining a table.
 */

/** Magenta accent sits near 295°; keep agents clear of it. */
const EXCLUDED_START = 280;
const EXCLUDED_END = 330;
const EXCLUDED_WIDTH = EXCLUDED_END - EXCLUDED_START;

function hashCode(value: string): number {
  let hash = 0;
  for (let i = 0; i < value.length; i += 1) {
    hash = (hash << 5) - hash + value.charCodeAt(i);
    hash |= 0; // keep it a 32-bit int
  }
  return Math.abs(hash);
}

/** Hue in degrees for an agent, avoiding the accent's band. */
export function agentHueDegrees(agentId: string): number {
  const usable = 360 - EXCLUDED_WIDTH;
  const hue = hashCode(agentId) % usable;
  // Shift anything landing at or past the excluded band past it, so the
  // distribution stays even instead of piling up at the boundary.
  return hue >= EXCLUDED_START ? hue + EXCLUDED_WIDTH : hue;
}

/** Bright identity colour — icon tiles, progress bars, feed rules. */
export function agentColor(agentId: string): string {
  return `hsl(${agentHueDegrees(agentId)} 72% 60%)`;
}

/** The same hue at low alpha, for fills behind text. */
export function agentColorSubtle(agentId: string): string {
  return `hsl(${agentHueDegrees(agentId)} 72% 60% / 0.14)`;
}

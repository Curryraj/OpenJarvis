import { beforeEach, describe, expect, it } from 'vitest';

import {
  CORE_SOURCE,
  allPanels,
  clearPanels,
  registerPanel,
  unregisterPanel,
  visiblePanels,
  type HubPanel,
} from './panels';

// The Hub's whole extensibility claim rests on this registry: adding a stack
// later should mean writing a connector and registering a panel, never editing
// DashboardPage. These cover the part that claim depends on — a panel for a
// disconnected source must not render, and ordering must not depend on what
// else happens to be registered.

const Stub = (() => null) as unknown as HubPanel['Component'];

function panel(over: Partial<HubPanel> = {}): HubPanel {
  return {
    id: 'p',
    title: 'Panel',
    source: CORE_SOURCE,
    span: 1,
    Component: Stub,
    ...over,
  };
}

beforeEach(() => {
  clearPanels();
});

describe('registration', () => {
  it('registers a panel', () => {
    registerPanel(panel({ id: 'live-activity', title: 'Live Activity' }));
    expect(allPanels().map((p) => p.id)).toEqual(['live-activity']);
  });

  it('replaces rather than duplicates when an id is registered twice', () => {
    // Hot module reload re-runs registration; stacking duplicates would show
    // the same panel twice in development and never in production.
    registerPanel(panel({ id: 'x', title: 'First' }));
    registerPanel(panel({ id: 'x', title: 'Second' }));
    expect(allPanels()).toHaveLength(1);
    expect(allPanels()[0].title).toBe('Second');
  });

  it('unregisters', () => {
    registerPanel(panel({ id: 'x' }));
    unregisterPanel('x');
    expect(allPanels()).toEqual([]);
  });
});

describe('availability', () => {
  it('always shows core panels', () => {
    registerPanel(panel({ id: 'core-one', source: CORE_SOURCE }));
    expect(visiblePanels([]).map((p) => p.id)).toEqual(['core-one']);
  });

  it('hides a panel whose source is not connected', () => {
    // The acceptance test for the seam: registering a Notion panel before
    // Notion exists must be harmless.
    registerPanel(panel({ id: 'notion-pending', source: 'notion' }));
    expect(visiblePanels([])).toEqual([]);
    expect(visiblePanels(['gcalendar'])).toEqual([]);
  });

  it('shows a panel once its source is connected', () => {
    registerPanel(panel({ id: 'notion-pending', source: 'notion' }));
    expect(visiblePanels(['notion']).map((p) => p.id)).toEqual(['notion-pending']);
  });

  it('mixes core and connected sources', () => {
    registerPanel(panel({ id: 'activity', source: CORE_SOURCE }));
    registerPanel(panel({ id: 'notion', source: 'notion' }));
    registerPanel(panel({ id: 'calendar', source: 'gcalendar' }));
    expect(visiblePanels(['notion']).map((p) => p.id)).toEqual(['activity', 'notion']);
  });
});

describe('ordering', () => {
  it('sorts by order, lowest first', () => {
    registerPanel(panel({ id: 'ambient', order: 10 }));
    registerPanel(panel({ id: 'needs-you', order: -10 }));
    expect(visiblePanels([]).map((p) => p.id)).toEqual(['needs-you', 'ambient']);
  });

  it('keeps registration order when order ties', () => {
    registerPanel(panel({ id: 'first' }));
    registerPanel(panel({ id: 'second' }));
    expect(visiblePanels([]).map((p) => p.id)).toEqual(['first', 'second']);
  });

  it('treats a missing order as 0 so a panel can sort above defaults', () => {
    registerPanel(panel({ id: 'default' }));
    registerPanel(panel({ id: 'urgent', order: -1 }));
    expect(visiblePanels([]).map((p) => p.id)).toEqual(['urgent', 'default']);
  });
});

import { describe, expect, it } from 'vitest';
import { TABS, pickTab } from './tabs';
import { clearScenario } from './scenario';

const p = (s) => new URLSearchParams(s);

describe('pickTab', () => {
  it('lists the four tabs in order', () => {
    expect(TABS.map((t) => t.id)).toEqual(['plan', 'watch', 'compare', 'craft']);
    expect(TABS.map((t) => t.label)).toEqual(['Plan', 'Watch', 'Compare', 'Race craft']);
  });
  it('uses a valid tab param', () => {
    expect(pickTab(p('tab=watch'))).toBe('watch');
    expect(pickTab(p('tab=craft&race=3'))).toBe('craft');
  });
  it('opens old links on the tab that shows what they shared', () => {
    expect(pickTab(p('plan=M20-H'))).toBe('compare');
    expect(pickTab(p('vs=M20-H~H30-S'))).toBe('compare');
    expect(pickTab(p('race=12'))).toBe('watch');
    expect(pickTab(p(''))).toBe('plan');
  });
  it('falls back on an unknown tab', () => {
    expect(pickTab(p('tab=xyz'))).toBe('plan');
    expect(pickTab(p('tab=xyz&race=1'))).toBe('watch');
  });
  it('keeps the tab when the circuit changes', () => {
    expect(clearScenario(p('tab=watch&race=3')).get('tab')).toBe('watch');
  });
});

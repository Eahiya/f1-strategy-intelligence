import { describe, expect, it } from 'vitest';
import { WELCOME_KEY, markWelcomeSeen, seenWelcome } from './welcome';

const store = () => {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)) };
};
const broken = { getItem: () => { throw new Error('blocked'); }, setItem: () => { throw new Error('blocked'); } };

describe('first-visit guide', () => {
  it('shows until dismissed', () => {
    const s = store();
    expect(seenWelcome(s)).toBe(false);
    markWelcomeSeen(s);
    expect(seenWelcome(s)).toBe(true);
    expect(s.getItem(WELCOME_KEY)).toBe('1');
  });
  it('survives blocked or missing storage', () => {
    expect(seenWelcome(broken)).toBe(false);
    expect(() => markWelcomeSeen(broken)).not.toThrow();
    expect(seenWelcome(undefined)).toBe(false);
    expect(() => markWelcomeSeen(undefined)).not.toThrow();
  });
});

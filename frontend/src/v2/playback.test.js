import { describe, expect, it } from 'vitest';
import { DEFAULT_SPEED, SPEEDS, playbackRate, raceClock } from './playback';

describe('playback speed', () => {
  it('starts at the real pace of the race', () => {
    expect(DEFAULT_SPEED).toBe('1');
    expect(SPEEDS.map((s) => s.value)).toEqual(['1', '2', '3', '4', '5', 'quick']);
  });

  it('runs race time at 1x to 5x real time', () => {
    expect(playbackRate('1', 5400, 57)).toBeCloseTo(0.001);     // race seconds per real millisecond
    expect(playbackRate('4', 5400, 57)).toBeCloseTo(0.004);
  });

  it('plays the whole race in about 40 s on quick', () => {
    expect(5400 / playbackRate('quick', 5400, 57) / 1000).toBeCloseTo(57 * 0.7);
  });

  it('falls back to real pace for an unknown speed', () => {
    expect(playbackRate('9', 5400, 57)).toBeCloseTo(0.001);
  });
});

describe('race clock', () => {
  it('shows hours, minutes and seconds of race time', () => {
    expect(raceClock(0)).toBe('0:00:00');
    expect(raceClock(83.9)).toBe('0:01:23');
    expect(raceClock(5465.2)).toBe('1:31:05');
  });
});

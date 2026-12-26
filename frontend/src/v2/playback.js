// Playback speed for the race views: real pace by default, up to 5x, or the whole race in about 40 s.

export const QUICK_MS_PER_LAP = 700; // "quick": a 57-lap race takes about 40 s

export const SPEEDS = [
  { value: '1', label: 'Real pace' },
  { value: '2', label: '2×' },
  { value: '3', label: '3×' },
  { value: '4', label: '4×' },
  { value: '5', label: '5×' },
  { value: 'quick', label: 'Whole race in 40 s' },
];

export const DEFAULT_SPEED = '1';

/** Race seconds per real millisecond. end: the race's length in race seconds. */
export function playbackRate(speed, end, raceLaps) {
  if (speed === 'quick') return end / (raceLaps * QUICK_MS_PER_LAP);
  const x = Number(speed);
  return (SPEEDS.some((s) => s.value === speed) && x > 0 ? x : 1) / 1000;
}

/** Race time as h:mm:ss. */
export function raceClock(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  const pad = (n) => String(n).padStart(2, '0');
  return `${Math.floor(s / 3600)}:${pad(Math.floor((s % 3600) / 60))}:${pad(s % 60)}`;
}

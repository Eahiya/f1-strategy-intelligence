import React from 'react';
import { SPEEDS, raceClock } from '../playback';

/** Play / pause, the playback speed and the race clock, shared by the simulated and the real race. */
export default function PlaybackControls({ playing, finished, toggle, speed, setSpeed, t, end }) {
  return (
    <div className="flex flex-wrap items-center gap-3">
      <button type="button" className="btn" onClick={toggle} aria-label={playing ? 'Pause' : finished ? 'Replay the race' : 'Play'}>
        {playing ? 'Pause' : finished ? 'Replay' : 'Play'}
      </button>
      <label className="flex items-center gap-2 text-[14px]">
        <span className="muted">Speed</span>
        <select value={speed} onChange={(e) => setSpeed(e.target.value)} aria-label="Playback speed">
          {SPEEDS.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
        </select>
      </label>
      <span className="text-[14px] muted" data-testid="race-clock">
        Race time <span className="num font-semibold text-[var(--text)]">{raceClock(Math.min(t, end))}</span> of {raceClock(end)}
      </span>
    </div>
  );
}

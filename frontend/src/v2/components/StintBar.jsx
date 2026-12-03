import React from 'react';
import { COMPOUND_COLORS, COMPOUND_NAMES } from '../theme';

/** A race strategy drawn as tyre-coloured stints across the race distance, like a pit-wall strategy board.
 *  stints: [{compound, laps}] in order. `ruler` draws lap ticks every 10 laps with pit laps marked. */
export default function StintBar({ stints, raceLaps, height = 18, ruler = false, labels = true, muted = false }) {
  const total = raceLaps || stints.reduce((a, s) => a + s.laps, 0);
  let lap = 0;
  const pitLaps = [];
  stints.forEach((s, i) => {
    lap += s.laps;
    if (i < stints.length - 1) pitLaps.push(lap);
  });
  const title = stints.map((s) => `${COMPOUND_NAMES[s.compound] || s.compound} ${s.laps} laps`).join(', ');
  const ticks = [];
  for (let t = 10; t < total; t += 10) ticks.push(t);
  return (
    <div className="w-full">
      <div className="relative flex w-full gap-[2px]" style={{ height }} role="img" aria-label={title} title={title}>
        {stints.map((s, i) => {
          const pct = (100 * s.laps) / total;
          return (
            <div key={i} className="relative rounded-[2px] overflow-hidden"
                 style={{ width: `${pct}%`, background: COMPOUND_COLORS[s.compound] || '#3a4149',
                          opacity: muted ? 0.82 : 1 }}>
              {labels && height >= 16 && s.laps * (height >= 30 ? 1 : 1.6) >= 0.1 * total && (
                <span className="absolute inset-0 flex items-center px-2 text-[12px] font-bold text-[#0e1114] whitespace-nowrap num">
                  {height >= 30 ? `${COMPOUND_NAMES[s.compound] || s.compound} · ${s.laps} laps` : s.laps}
                </span>
              )}
            </div>
          );
        })}
      </div>
      {ruler && (
        <div className="relative h-6 mt-1 text-[11px] num" aria-hidden="true">
          {ticks.map((t) => (
            <span key={t} className="absolute top-0 h-[5px] w-px bg-[var(--rule-strong)]" style={{ left: `${(100 * t) / total}%` }} />
          ))}
          <span className="absolute left-0 top-[6px] muted">Lap 1</span>
          {pitLaps.map((p) => (
            <span key={p} className="absolute top-[6px] -translate-x-1/2 text-[var(--text)] font-semibold"
                  style={{ left: `${(100 * p) / total}%` }}>
              ▲ {p}
            </span>
          ))}
          <span className="absolute right-0 top-[6px] muted">{total}</span>
        </div>
      )}
    </div>
  );
}

export function stintsFromPlan(compounds, pitLaps, raceLaps) {
  const bounds = [0, ...pitLaps, raceLaps];
  return compounds.map((c, i) => ({ compound: c, laps: bounds[i + 1] - bounds[i] }));
}

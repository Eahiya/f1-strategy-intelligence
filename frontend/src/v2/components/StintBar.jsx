import React from 'react';
import { COMPOUND_COLORS, COMPOUND_NAMES } from '../theme';

/** A race strategy drawn as tyre-coloured stints across the race distance.
 *  stints: [{compound, laps}] in order. */
export default function StintBar({ stints, raceLaps, height = 18, ticks = false, labels = true }) {
  const total = raceLaps || stints.reduce((a, s) => a + s.laps, 0);
  let lap = 0;
  const pitLaps = [];
  stints.forEach((s, i) => {
    lap += s.laps;
    if (i < stints.length - 1) pitLaps.push(lap);
  });
  const title = stints.map((s) => `${COMPOUND_NAMES[s.compound] || s.compound} ${s.laps} laps`).join(', ');
  return (
    <div className="w-full">
      <div className="relative flex w-full gap-[3px]" style={{ height }} role="img" aria-label={title} title={title}>
        {stints.map((s, i) => (
          <div
            key={i}
            className="relative rounded-[3px] overflow-hidden"
            style={{ width: `${(100 * s.laps) / total}%`, background: COMPOUND_COLORS[s.compound] || '#555' }}
          >
            {labels && height >= 18 && (
              <span className="absolute inset-0 flex items-center px-2 text-[12px] font-semibold text-[#111316] whitespace-nowrap num">
                {(COMPOUND_NAMES[s.compound] || s.compound).charAt(0)} · {s.laps}
              </span>
            )}
          </div>
        ))}
      </div>
      {ticks && (
        <div className="relative h-5 mt-1 text-[11px] muted num">
          <span className="absolute left-0">Lap 1</span>
          {pitLaps.map((p) => (
            <span key={p} className="absolute -translate-x-1/2" style={{ left: `${(100 * p) / total}%` }}>
              pit {p}
            </span>
          ))}
          <span className="absolute right-0">{total}</span>
        </div>
      )}
    </div>
  );
}

export function stintsFromPlan(compounds, pitLaps, raceLaps) {
  const bounds = [0, ...pitLaps, raceLaps];
  return compounds.map((c, i) => ({ compound: c, laps: bounds[i + 1] - bounds[i] }));
}

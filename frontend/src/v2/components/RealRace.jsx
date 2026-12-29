import React, { memo, useMemo, useState } from 'react';
import { getRaceTrace, getTrack, useAsync } from '../api';
import { leaderOn, officialChanges, raceEnd, runningOrder, seekLap, teamColour, tyreOn } from '../realRace';
import { pointAlong } from '../sampleRace';
import { COMPOUND_COLORS, COMPOUND_NAMES } from '../theme';
import { TrackRow } from './StintBar';
import { LoadingState } from './States';
import PlaybackControls from './PlaybackControls';
import usePlayback from './usePlayback';
import About from './About';

const NEUTRAL_NAMES = { SC: 'Safety car', VSC: 'Virtual safety car', RED: 'Red flag' };
const ordinal = (n) => `${n}${['th', 'st', 'nd', 'rd'][(n % 100 > 10 && n % 100 < 14) ? 0 : n % 10] || 'th'}`;

/** The circuit with a dot per car in team colours, placed by its real lap times. The second car of a team has a
 *  white ring. Cars making a stop wait beside the start line; retired cars leave the map. */
function RaceMap({ outline, drivers, order, neutral, picked }) {
  const { points, viewbox: [w, h] } = outline;
  const pad = 60;
  const d = `M${points.map((p) => p.join(',')).join('L')}Z`;
  const [a, b] = [points[points.length - 1], points[1]];
  const len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  const normal = [-(b[1] - a[1]) / len, (b[0] - a[0]) / len];
  const [sx, sy] = points[0];
  const second = useMemo(() => {
    const seen = new Set();
    return drivers.map((x) => (seen.has(x.team) ? true : (seen.add(x.team), false)));
  }, [drivers]);
  const colour = neutral ? '#ffd12e' : '#59636d';
  let inPit = 0;
  const dots = order.filter((r) => !r.out).map((r, place) => {
    const car = drivers[r.index];
    let xy;
    if (r.inPit) {
      const k = inPit++;
      xy = [sx + normal[0] * (48 + 26 * k), sy + normal[1] * (48 + 26 * k)];
    } else {
      xy = pointAlong(points, r.finished ? 0 : r.frac);
    }
    return { r, car, xy, place };
  });
  return (
    <figure className="m-0">
      <svg viewBox={`${-pad} ${-pad} ${w + 2 * pad} ${h + 2 * pad}`} className="w-full max-h-[460px]" role="img"
           aria-label={`Track map, ${order[0]?.driver} leading${neutral ? `, ${NEUTRAL_NAMES[neutral].toLowerCase()}` : ''}`}>
        <path d={d} fill="none" stroke="#252c33" strokeWidth={84} strokeLinejoin="round" />
        <path d={d} fill="none" stroke={colour} strokeWidth={8} strokeLinejoin="round" />
        <line x1={sx - normal[0] * 26} y1={sy - normal[1] * 26} x2={sx + normal[0] * 26} y2={sy + normal[1] * 26}
              stroke="#fff" strokeWidth={6} />
        {[...dots].reverse().map(({ r, car, xy: [x, y], place }) => {
          const label = place < 3 || r.index === picked;
          return (
            <g key={car.driver} opacity={picked != null && r.index !== picked ? 0.55 : 1}>
              <circle cx={x} cy={y} r={r.index === picked ? 19 : 14} fill={teamColour(car.team)}
                      stroke={second[r.index] ? '#ffffff' : '#0e1114'} strokeWidth={5} />
              {label && (
                <text x={x + 24} y={y - 14} fill="#e9ecef" fontSize={30} fontWeight={700} paintOrder="stroke"
                      stroke="#0e1114" strokeWidth={8}>{r.inPit ? `${car.driver} PIT` : car.driver}</text>
              )}
            </g>
          );
        })}
      </svg>
      {neutral && <figcaption className="text-[13px] font-semibold text-[#ffd12e] mt-1">{NEUTRAL_NAMES[neutral]}</figcaption>}
    </figure>
  );
}

function gapText(r, i, lap) {
  if (r.out) return 'Out';
  if (i === 0) return r.finished ? 'Winner' : `Lap ${lap}`;
  if (r.lapsDown) return `+${r.lapsDown} lap${r.lapsDown > 1 ? 's' : ''}`;
  if (r.gap == null) return '';
  return `+${r.gap.toFixed(1)} s`;
}

const RunningOrder = memo(function RunningOrder({ drivers, order, lap, picked, onPick }) {
  return (
    <ol className="flex flex-col text-[13px]" aria-label="Running order">
      {order.map((r, i) => {
        const car = drivers[r.index];
        const tyre = tyreOn(car, Math.min(r.done + 1, car.lap_times.length));
        return (
          <li key={car.driver}>
            <button type="button" onClick={() => onPick(r.index === picked ? null : r.index)} aria-pressed={r.index === picked}
                    className={`w-full flex items-center gap-2 py-[3px] px-1 rounded text-left border-b border-[var(--rule)]
                      ${r.index === picked ? 'bg-[var(--panel-2,#1c2228)]' : ''} ${r.out ? 'opacity-50' : ''}`}>
              <span className="num w-6 muted">{r.out ? '' : i + 1}</span>
              <span className="inline-block w-2.5 h-2.5 rounded-full shrink-0" style={{ background: teamColour(car.team) }} aria-hidden="true" />
              <span className="font-semibold w-9">{car.driver}</span>
              {tyre && COMPOUND_COLORS[tyre] && (
                <span className="inline-block w-2 h-2 rounded-full shrink-0" style={{ background: COMPOUND_COLORS[tyre] }}
                      title={COMPOUND_NAMES[tyre]} aria-label={`${COMPOUND_NAMES[tyre]} tyres`} />
              )}
              {r.inPit && <span className="text-[11px] font-semibold">PIT</span>}
              <span className="num ml-auto">{gapText(r, i, lap)}</span>
            </button>
          </li>
        );
      })}
    </ol>
  );
});

/** The real race played back on the circuit from every car's lap times. */
export default function RealRace({ season, round, circuit }) {
  const state = useAsync(() => getRaceTrace(season, round), [season, round]);
  const outline = useAsync(() => getTrack(circuit), [circuit]);
  const d = state.data;
  const raceLaps = d?.race_laps || 0;
  const end = d ? raceEnd(d.drivers) : 0;
  const { t, playing, toggle, speed, setSpeed, seek } = usePlayback(end, raceLaps, d && `${season}-${round}`);
  const [picked, setPicked] = useState(null);
  const order = useMemo(() => (d ? runningOrder(d.drivers, t) : []), [d, t]);
  const changes = useMemo(() => (d ? officialChanges(d.drivers) : []), [d]);
  const finished = d && t >= end;
  const onLap = d ? leaderOn(d.drivers, t, raceLaps) : 0;
  const neutral = d?.track.find((p) => onLap >= p.first && onLap <= p.last)?.kind;

  return (
    <section className="panel p-5 md:p-6" aria-labelledby="real-title">
      <h2 id="real-title" className="section-title">Watch the race</h2>
      <p className="muted text-[14px] reading mt-1">The real race, replayed from every car's lap times.</p>
      <About>
        Every car crosses the line at its real time on every lap, so the running order, gaps, pit stops and safety cars
        are as they happened. Within a lap each car moves at that lap's average speed.
        {d?.red_flag_cut_s > 0 && ` The ${Math.round(d.red_flag_cut_s / 60)} minutes stopped under the red flag are cut.`}
      </About>
      {state.error && <p className="mt-4 text-[14px]" data-testid="trace-unavailable">
        {state.error.message.replace(/^./, (c) => c.toUpperCase())}.</p>}
      {!d && state.loading && <LoadingState label="Loading lap timing" />}
      {d && (
        <div className="mt-5 flex flex-col gap-4">
          <div className="flex flex-wrap items-end gap-4">
            <label className="flex flex-col gap-1 grow min-w-[220px]">
              <span className="flex justify-between text-[13px]"><span className="muted">Lap</span>
                <span className="num font-semibold">{finished ? raceLaps : onLap} of {raceLaps}</span></span>
              <input type="range" min={1} max={raceLaps} step={1} value={finished ? raceLaps : onLap}
                     onChange={(e) => seek(seekLap(d.drivers, Number(e.target.value), raceLaps))} aria-label="Lap" />
            </label>
            <PlaybackControls playing={playing} finished={finished} toggle={toggle} speed={speed} setSpeed={setSpeed}
                              t={t} end={end} />
          </div>
          {d.track.length > 0 && (
            <div className="grid grid-cols-[56px_1fr] items-center gap-x-3">
              <div className="text-[13px] muted">Track</div>
              <TrackRow periods={d.track} raceLaps={raceLaps} />
            </div>
          )}
          <div className="grid grid-cols-1 lg:grid-cols-[1fr_250px] gap-6 items-start">
            {outline.data ? (
              <RaceMap outline={outline.data} drivers={d.drivers} order={order} neutral={neutral} picked={picked} />
            ) : <div className="muted text-[14px]">{outline.error ? 'No track outline for this circuit.' : 'Loading the circuit'}</div>}
            <RunningOrder drivers={d.drivers} order={order} lap={onLap} picked={picked} onPick={setPicked} />
          </div>
          {finished && changes.length > 0 && (
            <p className="text-[14px] reading" aria-live="polite">
              The official result differs from the order at the line:{' '}
              {changes.map((c) => `${c.driver} crossed ${ordinal(c.crossed)} and was classified ${ordinal(c.official)}`).join('; ')}
              , after a penalty or disqualification.
            </p>
          )}
        </div>
      )}
    </section>
  );
}

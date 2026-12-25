import React, { memo, useEffect, useMemo, useRef, useState } from 'react';
import { CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { getTrack, sampleRace, useAsync } from '../api';
import { cumulative, describeTrack, leaderLap, pitSentence, pointAlong, positionAt, samplePlans, seekTime, standingsAt } from '../sampleRace';
import { SERIES, TOOLTIP, planName } from '../theme';
import ChartLegend from './ChartLegend';
import StintBar, { TrackRow, stintsFromPlan } from './StintBar';
import { ErrorState, LoadingState } from './States';
import { PlanLabel } from './Tyre';

const N_RACES = 2000;
const MS_PER_LAP = 700; // playback speed: a 57-lap race takes about 40 s
const randomRace = () => Math.floor(Math.random() * N_RACES);
const reducedMotion = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

/** Race clock (seconds of simulated race time) that plays once per new race, and can be paused, replayed or
 *  moved to the end of any lap. */
function usePlayback(end, raceLaps, key) {
  const [t, setT] = useState(end);
  const [playing, setPlaying] = useState(false);
  const last = useRef(null);
  useEffect(() => {
    if (!end) return;
    if (reducedMotion()) { setT(end); setPlaying(false); } else { setT(0); setPlaying(true); }
  }, [end, key]);
  useEffect(() => {
    if (!playing) return undefined;
    const speed = end / (raceLaps * MS_PER_LAP);       // race seconds per real millisecond
    let frame;
    const tick = (now) => {
      const dt = last.current == null ? 0 : now - last.current;
      last.current = now;
      setT((x) => {
        const next = x + dt * speed;
        if (next >= end) { setPlaying(false); return end; }
        return next;
      });
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => { cancelAnimationFrame(frame); last.current = null; };
  }, [playing, end, raceLaps]);
  const toggle = () => {
    if (playing) setPlaying(false);
    else { if (t >= end) setT(0); setPlaying(true); }
  };
  return { t, playing, toggle, seek: (x) => { setPlaying(false); setT(x); } };
}

const TRACK_COLOUR = { SC: '#ffd12e', VSC: '#ffd12e' };

/** The real circuit, with one dot per plan placed by its simulated race time. Under a safety car or VSC the
 *  track turns yellow; a plan making a stop waits beside the start line. */
function TrackMap({ outline, plans, t, neutral }) {
  const { points, viewbox: [w, h] } = outline;
  const pad = 60;
  const d = `M${points.map((p) => p.join(',')).join('L')}Z`;
  const [a, b] = [points[points.length - 1], points[1]];
  const len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  const normal = [-(b[1] - a[1]) / len, (b[0] - a[0]) / len];
  const [sx, sy] = points[0];
  const pit = (k) => [sx + normal[0] * (48 + 26 * k), sy + normal[1] * (48 + 26 * k)];
  const colour = neutral ? TRACK_COLOUR[neutral] : '#59636d';
  return (
    <figure className="m-0">
      <svg viewBox={`${-pad} ${-pad} ${w + 2 * pad} ${h + 2 * pad}`} className="w-full max-h-[420px]" role="img"
           aria-label={`Track map${neutral ? `, ${neutral === 'SC' ? 'safety car' : 'virtual safety car'} out` : ''}`}>
        <path d={d} fill="none" stroke="#252c33" strokeWidth={84} strokeLinejoin="round" />
        <path d={d} fill="none" stroke={colour} strokeWidth={8} strokeLinejoin="round" />
        <line x1={sx - normal[0] * 26} y1={sy - normal[1] * 26} x2={sx + normal[0] * 26} y2={sy + normal[1] * 26}
              stroke="#fff" strokeWidth={6} />
        {[...plans.keys()].reverse().map((k) => {
          const pos = positionAt(plans[k], t);
          let [x, y] = pos.inPit ? pit(k) : pointAlong(points, pos.finished ? 0 : pos.frac);
          if (!pos.inPit) {   // each plan keeps its own lane, so plans running together stay visible
            const f = pos.finished ? 0 : pos.frac;
            const [ax, ay] = pointAlong(points, f - 0.003);
            const [bx, by] = pointAlong(points, f + 0.003);
            const l = Math.hypot(bx - ax, by - ay) || 1;
            const lane = (k - (plans.length - 1) / 2) * 24;
            x += (-(by - ay) / l) * lane;
            y += ((bx - ax) / l) * lane;
          }
          return (
            <g key={k}>
              <circle cx={x} cy={y} r={16} fill={SERIES[k]} stroke="#0e1114" strokeWidth={5} />
              {pos.inPit && <text x={x + 30} y={y + 9} fill="#e9ecef" fontSize={30} fontWeight={700}>PIT</text>}
            </g>
          );
        })}
      </svg>
      {neutral && (
        <figcaption className="text-[13px] font-semibold text-[#ffd12e] mt-1">
          {neutral === 'SC' ? 'Safety car' : 'Virtual safety car'}
        </figcaption>
      )}
    </figure>
  );
}

const GapChart = memo(function GapChart({ plans, track, raceLaps, lap }) {
  const cum = plans.map((p) => cumulative(p.lap_times));
  const data = Array.from({ length: raceLaps }, (_, i) => {
    const row = { lap: i + 1 };
    plans.forEach((_, k) => { row[`g${k}`] = i < lap ? cum[k][i] - cum[0][i] : null; });
    return row;
  });
  const all = plans.flatMap((_, k) => cum[k].map((t, i) => t - cum[0][i]));
  const lo = 5 * Math.floor((Math.min(0, ...all) - 1) / 5);
  const hi = 5 * Math.ceil((Math.max(0, ...all) + 1) / 5);
  return (
    <ResponsiveContainer width="100%" height={240}>
      <LineChart data={data} margin={{ top: 8, right: 12, bottom: 22, left: 0 }}>
        <CartesianGrid stroke="#252c33" vertical={false} />
        {track.map((p) => (
          <ReferenceArea key={`${p.kind}-${p.first}`} x1={p.first - 0.5} x2={p.last + 0.5} y1={lo} y2={hi}
                         fill={p.kind === 'SC' ? '#d9dde1' : '#8a949e'} fillOpacity={p.kind === 'SC' ? 0.14 : 0.08} ifOverflow="hidden" />
        ))}
        <XAxis dataKey="lap" type="number" domain={[1, raceLaps]} allowDecimals={false} stroke="#3a434c"
               ticks={[1, ...Array.from({ length: Math.floor(raceLaps / 10) }, (_, i) => (i + 1) * 10)]}
               label={{ value: 'Lap', position: 'insideBottom', offset: -12 }} />
        <YAxis domain={[lo, hi]} reversed width={56} stroke="#3a434c" allowDecimals={false}
               tickFormatter={(v) => (v === 0 ? '0' : `${v > 0 ? '+' : '−'}${Math.abs(v)} s`)} />
        <Tooltip contentStyle={TOOLTIP} labelFormatter={(l) => `Lap ${l}`}
                 formatter={(v, k) => [`${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)} s`, planName(plans[Number(k.slice(1))])]} />
        <ReferenceLine x={lap} stroke="#e10600" strokeWidth={1.5} />
        {plans.map((_, k) => (
          <Line key={k} dataKey={`g${k}`} stroke={SERIES[k]} dot={false} strokeWidth={k ? 1.75 : 2.5}
                isAnimationActive={false} connectNulls={false} />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
});

const Standings = memo(function Standings({ plans, lap, raceLaps }) {
  const rows = standingsAt(plans, lap);
  return (
    <div>
      <div className="muted text-[13px] mb-2">{lap >= raceLaps ? 'Finish' : `After lap ${lap}`}</div>
      <ol className="flex flex-col">
        {rows.map((r, i) => (
          <li key={r.index} className="flex items-center gap-3 py-2 border-b border-[var(--rule)] last:border-b-0">
            <span className="num font-semibold w-6">P{i + 1}</span>
            <span className="inline-block w-3 h-3 rounded-full shrink-0" style={{ background: SERIES[r.index] }} aria-hidden="true" />
            <PlanLabel plan={plans[r.index]} size={15} className="text-[14px] min-w-0" />
            <span className="num ml-auto text-[14px]">{i === 0 ? 'Leader' : `+${r.gap.toFixed(1)} s`}</span>
          </li>
        ))}
      </ol>
    </div>
  );
});

/** One of the 2,000 simulated races, played on the real circuit for the best plan and its two nearest rivals. */
export default function SampleRace({ era, circuit, ranked, overrides, race: chosen, onRace }) {
  const plans = useMemo(() => samplePlans(ranked).map((r) => ({ compounds: r.compounds, pit_laps: r.pit_laps })),
                        [ranked]);
  const plansKey = JSON.stringify(plans);
  // The race on screen is part of the shareable link; with none chosen yet, draw one and record it.
  const [drawn] = useState(randomRace);
  const race = chosen ?? drawn;
  useEffect(() => { if (chosen == null) onRace(drawn, { replace: true }); }, [chosen, drawn]); // eslint-disable-line react-hooks/exhaustive-deps
  const setRace = (r) => onRace(r);
  const state = useAsync(() => sampleRace({ era, circuit, plans, race, ...overrides }),
                         [era, circuit, plansKey, race, overrides]);
  const d = state.data;
  const raceLaps = d?.race_laps || 0;
  const outline = useAsync(() => getTrack(circuit), [circuit]);
  const cums = useMemo(() => (d ? d.plans.map((p) => cumulative(p.lap_times)) : []), [d]);
  const end = cums.length ? Math.max(...cums.map((c) => c[c.length - 1])) : 0;
  const { t, playing, toggle, seek } = usePlayback(end, raceLaps, d && `${d.race}-${plansKey}-${JSON.stringify(overrides)}`);
  const onLap = d ? leaderLap(d.plans, t, raceLaps) : 0;          // the lap the leader is on
  const finished = d && t >= end;
  const lap = finished ? raceLaps : Math.max(1, onLap - 1);       // laps the leader has completed
  const neutral = d?.track.find((p) => onLap >= p.first && onLap <= p.last)?.kind;
  const scrub = (l) => seek(seekTime(cums, l, raceLaps));
  const final = d && standingsAt(d.plans, raceLaps);

  return (
    <section className="panel p-5 md:p-6" aria-labelledby="sample-title">
      <h2 id="sample-title" className="section-title">Watch one simulated race</h2>
      <p className="muted text-[14px] reading mt-1">
        The figures above average 2,000 simulated races. This is one of them, played on the real circuit. Safety cars fall at random,
        at this circuit's rate, and all three plans run through the same race. Each plan reacts as a team would: it
        stops sooner when its tyres wear faster than expected, later when they last, and comes in early for a safety car.
      </p>
      {state.error && <div className="mt-4"><ErrorState error={state.error} onRetry={state.retry} /></div>}
      {!d && state.loading && <LoadingState label="Drawing a race" />}
      {d && (
        <div className={`mt-5 flex flex-col gap-5 transition-opacity ${state.loading ? 'opacity-60' : ''}`} aria-busy={state.loading}>
          <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
            <div>
              <div className="num font-semibold text-[17px]">Race {(d.race + 1).toLocaleString('en-GB')} of {N_RACES.toLocaleString('en-GB')}</div>
              <div className="muted text-[14px]">{describeTrack(d.track)}</div>
            </div>
            <div className="flex gap-2 ml-auto">
              <button type="button" className="btn" onClick={toggle} aria-label={playing ? 'Pause' : finished ? 'Replay the race' : 'Play'}>
                {playing ? 'Pause' : finished ? 'Replay' : 'Play'}
              </button>
              <button type="button" className="btn btn-primary" onClick={() => setRace(randomRace())}>Draw another race</button>
            </div>
          </div>

          <label className="flex flex-col gap-1">
            <span className="flex justify-between text-[13px]"><span className="muted">Lap</span>
              <span className="num font-semibold">{finished ? raceLaps : onLap} of {raceLaps}</span></span>
            <input type="range" min={1} max={raceLaps} step={1} value={finished ? raceLaps : onLap}
                   onChange={(e) => scrub(Number(e.target.value))} aria-label="Lap" />
          </label>

          {outline.data && (
            <div className="grid grid-cols-1 lg:grid-cols-[1fr_280px] gap-6 items-start">
              <TrackMap outline={outline.data} plans={d.plans} t={t} neutral={neutral} />
              <Standings plans={d.plans} lap={lap} raceLaps={raceLaps} />
            </div>
          )}

          <div className="flex flex-col gap-2">
            <div className="grid grid-cols-[96px_1fr] md:grid-cols-[200px_1fr] items-center gap-x-4">
              <div className="text-[13px] muted">Track</div>
              <TrackRow periods={d.track} raceLaps={raceLaps} />
            </div>
            {d.plans.map((p, k) => (
              <div key={p.label + k} className="grid grid-cols-[96px_1fr] md:grid-cols-[200px_1fr] items-start gap-x-4 py-1">
                <div className="flex items-center gap-2 pt-[2px] min-w-0">
                  <span className="inline-block w-3 h-3 rounded-full shrink-0" style={{ background: SERIES[k] }} aria-hidden="true" />
                  <PlanLabel plan={p} size={15} className="text-[14px]" />
                </div>
                <div className="relative">
                  <StintBar stints={stintsFromPlan(p.compounds, p.pit_laps, raceLaps)} raceLaps={raceLaps} height={20} periods={d.track} />
                  <span aria-hidden="true" className="absolute top-0 h-[20px] bg-[var(--bg)] opacity-70 pointer-events-none"
                        style={{ left: `${(100 * lap) / raceLaps}%`, right: 0 }} />
                  <div className="muted text-[12px] mt-1">
                    Pits on {p.pits.map((x) => pitSentence(x, d.pit_loss_s)).join('; ')}.
                  </div>
                </div>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-[1fr_280px] gap-6">
            <div>
              <h3 className="font-semibold text-[15px]">Gap to the recommended plan</h3>
              <p className="muted text-[13px] mb-2">Below the line is ahead of it. Shaded laps ran under a safety car or virtual safety car.</p>
              <ChartLegend items={d.plans.map((p, k) => ({ color: SERIES[k], plan: p }))} />
              <GapChart plans={d.plans} track={d.track} raceLaps={raceLaps} lap={lap} />
            </div>
            <div>
              {!outline.data && <Standings plans={d.plans} lap={lap} raceLaps={raceLaps} />}
              {finished && final.length > 1 && (
                <p className="text-[14px] reading mt-4" aria-live="polite">
                  {final[0].index === 0
                    ? `The recommended plan wins this race by ${final[1].gap.toFixed(1)} s.`
                    : `${planName(d.plans[final[0].index])} wins this one, ${final[1].gap.toFixed(1)} s ahead. Over all 2,000 races the recommended plan is quicker on average, but a single race can go either way.`}
                </p>
              )}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

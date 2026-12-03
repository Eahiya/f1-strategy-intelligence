import React, { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { getCircuits, optimize, simulateStrategy, useAsync } from '../api';
import { useEra } from '../components/AppShell';
import CircuitPicker from '../components/CircuitPicker';
import DistributionChart from '../components/DistributionChart';
import StintBar, { stintsFromPlan } from '../components/StintBar';
import { AsyncView, ErrorState, LoadingState } from '../components/States';
import { COMPOUND_NAMES, SERIES, formatGap, formatPct, formatRaceTime, formatSec, planName } from '../theme';

function useDebounced(value, ms) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

function Stat({ label, value, sub }) {
  return (
    <div>
      <div className="muted text-[13px]">{label}</div>
      <div className="num text-[26px] font-semibold leading-tight">{value}</div>
      {sub && <div className="muted text-[12px]">{sub}</div>}
    </div>
  );
}

function LapTrace({ ranked, raceLaps }) {
  const top = ranked.slice(0, 3);
  const data = Array.from({ length: raceLaps }, (_, i) => {
    const row = { lap: i + 1 };
    top.forEach((r, k) => {
      row[`s${k}`] = r.lap_mean[i];
    });
    return row;
  });
  const lo = Math.min(...top.flatMap((r) => r.lap_mean));
  const hi = Math.max(...top.flatMap((r) => r.lap_mean));
  return (
    <ResponsiveContainer width="100%" height={240}>
      <LineChart data={data} margin={{ top: 8, right: 12, bottom: 22, left: 0 }}>
        <CartesianGrid stroke="#2b3036" vertical={false} />
        <XAxis dataKey="lap" stroke="#2b3036" label={{ value: 'Lap', position: 'insideBottom', offset: -12 }} />
        <YAxis domain={[Math.floor(lo - 0.5), Math.ceil(hi + 0.5)]} width={44} stroke="#2b3036"
               tickFormatter={(v) => `${v.toFixed(0)}`} label={{ value: 's', position: 'insideTopLeft', offset: 0 }} />
        <Tooltip contentStyle={{ background: '#20242a', border: '1px solid #2b3036', borderRadius: 6 }}
                 labelFormatter={(l) => `Lap ${l}`}
                 formatter={(v, k) => [`${v.toFixed(2)} s`, planName(top[Number(k.slice(1))])]} />
        <Legend verticalAlign="top" height={28}
                formatter={(k) => <span className="text-[13px] text-[var(--text)]">{planName(top[Number(k.slice(1))])}</span>} />
        {top[0].pit_laps.map((p) => (
          <ReferenceLine key={p} x={p} stroke="#e10600" strokeDasharray="3 3" />
        ))}
        {top.map((_, k) => (
          <Line key={k} dataKey={`s${k}`} stroke={SERIES[k]} dot={false} strokeWidth={k ? 1.5 : 2} isAnimationActive={false} />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

function BuildYourOwn({ era, circuit, raceLaps, allowed, overrides }) {
  const [stints, setStints] = useState([{ compound: allowed[1] || allowed[0], end: Math.round(raceLaps / 2) },
                                        { compound: allowed[allowed.length - 1], end: raceLaps }]);
  const [state, setState] = useState({ loading: false, error: null, data: null });
  useEffect(() => setState({ loading: false, error: null, data: null }), [era, circuit]);
  const update = (i, patch) => setStints((s) => s.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const run = () => {
    setState({ loading: true, error: null, data: null });
    simulateStrategy({ era, circuit, compounds: stints.map((s) => s.compound),
                       pit_laps: stints.slice(0, -1).map((s) => Number(s.end)), ...overrides })
      .then((data) => setState({ loading: false, error: null, data }))
      .catch((error) => setState({ loading: false, error, data: null }));
  };
  return (
    <section className="panel p-5">
      <h2 className="text-[20px] font-semibold">Try your own plan</h2>
      <p className="muted text-[14px] reading">Set each stint's tyre and the lap you pit on. The plan is simulated on the
        same races as the recommendation, so the comparison is like for like.</p>
      <div className="flex flex-col gap-2 mt-4">
        {stints.map((s, i) => (
          <div key={i} className="flex flex-wrap items-center gap-3">
            <span className="muted w-16 text-[13px]">Stint {i + 1}</span>
            <select value={s.compound} onChange={(e) => update(i, { compound: e.target.value })}
                    aria-label={`Stint ${i + 1} tyre`}>
              {allowed.map((c) => <option key={c} value={c}>{COMPOUND_NAMES[c]}</option>)}
            </select>
            {i < stints.length - 1 ? (
              <label className="flex items-center gap-2 text-[14px]">
                pit on lap
                <input className="field w-20 num" type="number" min={1} max={raceLaps - 1} value={s.end}
                       onChange={(e) => update(i, { end: e.target.value })} />
              </label>
            ) : (
              <span className="muted text-[14px]">to the flag (lap {raceLaps})</span>
            )}
            {stints.length > 2 && (
              <button type="button" className="btn text-[13px]" onClick={() => setStints((x) => x.filter((_, j) => j !== i)
                .map((y, j, arr) => (j === arr.length - 1 ? { ...y, end: raceLaps } : y)))}>Remove</button>
            )}
          </div>
        ))}
      </div>
      <div className="flex gap-2 mt-4">
        {stints.length < 4 && (
          <button type="button" className="btn" onClick={() => setStints((x) => {
            const last = x[x.length - 1];
            const prevEnd = x.length > 1 ? Number(x[x.length - 2].end) : 0;
            return [...x.slice(0, -1), { ...last, end: Math.round((prevEnd + raceLaps) / 2) },
                    { compound: allowed[0], end: raceLaps }];
          })}>Add a stop</button>
        )}
        <button type="button" className="btn btn-primary" onClick={run} disabled={state.loading}>
          {state.loading ? 'Simulating…' : 'Simulate plan'}
        </button>
      </div>
      {state.error && <div className="mt-4 text-[var(--bad)]" role="alert">{state.error.message}</div>}
      {state.data && (
        <div className="mt-5">
          <StintBar stints={stintsFromPlan(state.data.compounds, state.data.pit_laps, raceLaps)} raceLaps={raceLaps}
                    height={28} ticks />
          <div className="grid grid-cols-2 md:grid-cols-3 gap-4 mt-4">
            <Stat label="Expected race time" value={formatRaceTime(state.data.mean)} />
            <Stat label="Vs recommended plan" value={formatGap(state.data.rank_vs_optimal.gap_to_best)}
                  sub={state.data.rank_vs_optimal.best_label} />
            <Stat label="Beats it head-to-head" value={formatPct(state.data.rank_vs_optimal.win_prob_vs_best)}
                  sub="of simulated races" />
          </div>
        </div>
      )}
    </section>
  );
}

function Results({ era, circuit, info }) {
  const [sc, setSc] = useState(null);
  const [pit, setPit] = useState(null);
  useEffect(() => { setSc(null); setPit(null); }, [era, circuit]);
  const dsc = useDebounced(sc, 350);
  const dpit = useDebounced(pit, 350);
  const overrides = useMemo(() => ({
    ...(dsc != null ? { sc_per_race: dsc } : {}), ...(dpit != null ? { pit_loss_s: dpit } : {}) }), [dsc, dpit]);
  const state = useAsync(() => optimize({ era, circuit, ...overrides }), [era, circuit, overrides]);
  const scVal = sc ?? info.sc_per_race;
  const pitVal = pit ?? info.pit_loss_s;
  const allowed = ['SOFT', 'MEDIUM', 'HARD'].filter((c) => c in info.max_stint && (!info.allocation || c in info.allocation));

  return (
    <div className="flex flex-col gap-6">
      <header>
        <h1 className="text-[40px] md:text-[52px] font-bold leading-none">{info.name}</h1>
        <p className="muted mt-2 reading">
          {info.country}, {info.race_laps} laps. A pit stop here costs {formatSec(info.pit_loss_s)} on average
          ({formatSec(info.pit_loss_sc_s)} under a safety car), and races have averaged{' '}
          {info.sc_per_race.toFixed(1)} safety cars, measured over {info.n_races} {info.n_races === 1 ? 'race' : 'races'}.
          {info.allocation && ` Tyres: ${info.allocation.HARD} hard, ${info.allocation.MEDIUM} medium, ${info.allocation.SOFT} soft.`}
        </p>
      </header>

      {state.error && <ErrorState error={state.error} onRetry={state.retry} />}
      {!state.data && state.loading && <LoadingState label="Simulating 2,000 races per plan" />}
      {state.data && (
        <div className={`flex flex-col gap-6 ${state.loading ? 'opacity-60' : ''}`}>
          <section className="panel p-5 md:p-6">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-[22px] font-semibold">Recommended: {planName(state.data.ranked[0])}</h2>
              <span className="muted text-[13px] num">{state.data.n_simulations.toLocaleString()} simulated races per plan</span>
            </div>
            <div className="mt-4">
              <StintBar stints={stintsFromPlan(state.data.ranked[0].compounds, state.data.ranked[0].pit_laps, state.data.race_laps)}
                        raceLaps={state.data.race_laps} height={44} ticks />
            </div>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mt-5">
              <Stat label="Expected race time" value={formatRaceTime(state.data.ranked[0].mean)} />
              <Stat label="Ahead of next plan" value={state.data.ranked[1] ? formatSec(state.data.ranked[1].gap_to_best) : '–'}
                    sub="on average" />
              <Stat label="Beats next plan" value={formatPct(state.data.ranked[0].win_prob_vs_next)} sub="of simulated races" />
              <Stat label="Likely range" value={`${formatRaceTime(state.data.ranked[0].p10)}–${formatRaceTime(state.data.ranked[0].p90).split(':').slice(-2).join(':')}`}
                    sub="10th to 90th percentile" />
            </div>
            <p className="mt-5 reading leading-relaxed">{state.data.explanation}</p>
          </section>

          <section>
            <h2 className="text-[18px] font-semibold mb-3">Other plans</h2>
            <div className="flex flex-col gap-3">
              {state.data.ranked.slice(1, 5).map((r) => (
                <div key={r.label + r.stops} className="grid grid-cols-1 md:grid-cols-[220px_1fr_90px] items-center gap-2 md:gap-4">
                  <div className="text-[14px]">{planName(r)}</div>
                  <StintBar stints={stintsFromPlan(r.compounds, r.pit_laps, state.data.race_laps)} raceLaps={state.data.race_laps} height={18} />
                  <div className="num text-right">{formatGap(r.gap_to_best)}</div>
                </div>
              ))}
            </div>
          </section>

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
            <section className="panel p-5">
              <h2 className="text-[18px] font-semibold">How often each plan finishes where</h2>
              <p className="muted text-[13px] mb-2">Safety cars, tyre wear uncertainty and lap-to-lap noise spread the outcomes.</p>
              <DistributionChart ranked={state.data.ranked} n={state.data.n_simulations} />
            </section>
            <section className="panel p-5">
              <h2 className="text-[18px] font-semibold">Average lap time through the race</h2>
              <p className="muted text-[13px] mb-2">Red dashes mark the recommended pit laps. Safety-car laps lift the average.</p>
              <LapTrace ranked={state.data.ranked} raceLaps={state.data.race_laps} />
            </section>
          </div>
        </div>
      )}

      <section className="panel p-5">
        <h2 className="text-[20px] font-semibold">What if</h2>
        <p className="muted text-[14px] reading">Change the measured conditions and the plans are re-simulated.</p>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6 mt-4">
          <label className="flex flex-col gap-1">
            <span>Safety cars per race: <span className="num font-semibold">{Number(scVal).toFixed(1)}</span></span>
            <input type="range" min={0} max={3} step={0.1} value={scVal} onChange={(e) => setSc(Number(e.target.value))} />
          </label>
          <label className="flex flex-col gap-1">
            <span>Pit stop cost: <span className="num font-semibold">{Number(pitVal).toFixed(1)} s</span></span>
            <input type="range" min={5} max={60} step={0.5} value={pitVal} onChange={(e) => setPit(Number(e.target.value))} />
          </label>
        </div>
        {(sc != null || pit != null) && (
          <button type="button" className="btn mt-4" onClick={() => { setSc(null); setPit(null); }}>Reset to measured values</button>
        )}
      </section>

      <BuildYourOwn era={era} circuit={circuit} raceLaps={info.race_laps} allowed={allowed} overrides={overrides} />
    </div>
  );
}

export default function StrategyLab() {
  const { era, erasError, retryEras } = useEra();
  const [params, setParams] = useSearchParams();
  const circuits = useAsync(() => (era ? getCircuits(era) : Promise.resolve(null)), [era]);
  const list = circuits.data || [];
  const selected = list.find((c) => c.id === params.get('circuit')) || list.find((c) => c.id === 'monza') || list[0];
  const choose = (id) => {
    const next = new URLSearchParams(params);
    next.set('circuit', id);
    setParams(next);
  };
  if (erasError) return <ErrorState error={erasError} onRetry={retryEras} />;
  if (!era) return <LoadingState />;
  return (
    <div className="grid grid-cols-1 lg:grid-cols-[260px_1fr] gap-6 lg:gap-8">
      <AsyncView state={circuits} label="Loading circuits">
        {(cs) => <CircuitPicker circuits={cs} value={selected?.id} onChange={choose} />}
      </AsyncView>
      <div className="min-w-0">{selected && <Results era={era} circuit={selected.id} info={selected} />}</div>
    </div>
  );
}

import React, { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { getCircuits, optimize, simulateStrategy, useAsync } from '../api';
import { useEra } from '../components/AppShell';
import ChartLegend from '../components/ChartLegend';
import DistributionChart from '../components/DistributionChart';
import RailLayout from '../components/Rail';
import SampleRace from '../components/SampleRace';
import StintBar, { stintsFromPlan } from '../components/StintBar';
import { ErrorState, LoadingState } from '../components/States';
import { PlanLabel, TyreGlyph } from '../components/Tyre';
import { groupMirrors, isMirror } from '../plans';
import { clearScenario, readScenario, writeScenario } from '../scenario';
import HeadToHead from '../components/HeadToHead';
import CopyLink from '../components/CopyLink';
import Undercut from '../components/Undercut';
import Traffic from '../components/Traffic';
import { passLine } from '../undercut';
import LabTabs from '../components/LabTabs';
import About from '../components/About';
import Welcome from '../components/Welcome';
import { pickTab } from '../tabs';
import { COMPOUND_NAMES, SERIES, TIE_S, TOOLTIP, formatClock, formatGap, formatPct, formatRaceTime, formatSec, planName } from '../theme';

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
    <div className="min-w-0">
      <div className="muted text-[13px]">{label}</div>
      <div className="num text-[26px] md:text-[28px] font-semibold leading-tight">{value}</div>
      {sub && <div className="muted text-[12px] leading-snug mt-[2px]">{sub}</div>}
    </div>
  );
}

function Fact({ label, children }) {
  return (
    <div className="flex flex-col">
      <dt className="muted text-[12px]">{label}</dt>
      <dd className="num text-[17px] font-semibold flex items-center gap-1">{children}</dd>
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
  const vals = top.flatMap((r) => r.lap_mean);
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  return (
    <>
      <ChartLegend items={[...top.map((r, k) => ({ color: SERIES[k], plan: r })),
                           { color: '#e10600', label: 'Recommended pit lap', dashed: true }]} />
      <ResponsiveContainer width="100%" height={230}>
        <LineChart data={data} margin={{ top: 8, right: 12, bottom: 22, left: 0 }}>
          <CartesianGrid stroke="#252c33" vertical={false} />
          <XAxis dataKey="lap" type="number" domain={[1, raceLaps]} ticks={[1, ...Array.from({ length: Math.floor(raceLaps / 10) }, (_, i) => (i + 1) * 10)]}
                 stroke="#3a434c" label={{ value: 'Lap', position: 'insideBottom', offset: -12 }} />
          <YAxis domain={[Math.floor(lo - 0.3), Math.ceil(hi + 0.3)]} width={52} stroke="#3a434c" allowDecimals={false}
                 tickFormatter={(v) => `${v.toFixed(0)} s`} />
          <Tooltip contentStyle={TOOLTIP} labelFormatter={(l) => `Lap ${l}`}
                   formatter={(v, k) => [`${v.toFixed(2)} s`, planName(top[Number(k.slice(1))])]} />
          {top[0].pit_laps.map((p) => (
            <ReferenceLine key={p} x={p} stroke="#e10600" strokeDasharray="4 3" />
          ))}
          {top.map((_, k) => (
            <Line key={k} dataKey={`s${k}`} stroke={SERIES[k]} dot={false} strokeWidth={k ? 1.5 : 2.25} isAnimationActive={false} />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </>
  );
}

function Recommendation({ data }) {
  const [best, next] = data.ranked;
  const alt = data.ranked.find((r) => r.stops !== best.stops);
  const tie = next && next.gap_to_best < TIE_S;
  const mirror = tie && isMirror(best, next);
  return (
    <section className="panel p-5 md:p-7" aria-labelledby="rec-title">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1">
        <h2 id="rec-title" className="muted text-[14px] font-medium">Recommended plan</h2>
        <span className="muted text-[13px] num">{data.n_simulations.toLocaleString()} simulated races per plan</span>
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1">
        <PlanLabel plan={best} size={30} className="text-[34px] md:text-[40px] leading-none display" />
        <span className="text-[17px] muted">
          {best.compounds.map((c) => COMPOUND_NAMES[c]).join(' → ')}, pit on lap {best.pit_laps.join(' and ')}
        </span>
      </div>
      <div className="mt-6">
        <StintBar stints={stintsFromPlan(best.compounds, best.pit_laps, data.race_laps)} raceLaps={data.race_laps}
                  height={46} ruler />
      </div>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-x-6 gap-y-5 mt-6">
        <Stat label="Expected race time" value={formatRaceTime(best.mean)} sub="average over simulated races" />
        <Stat label="Likely range" value={<span className="text-[22px] md:text-[24px]">{formatClock(best.p10)} – {formatClock(best.p90)}</span>}
              sub="middle 80% of simulated races" />
        {tie ? (
          <Stat label="Next-best plan" value={mirror ? 'Either order' : 'Too close to call'}
                sub={`${planName(next)}: ${formatGap(next.gap_to_best)} on average, ahead in ${
                  formatPct(1 - best.win_prob_vs_next)} of races`} />
        ) : (
          <Stat label="Beats the next-best plan" value={formatPct(best.win_prob_vs_next)}
                sub={next ? `of races; ${planName(next)} is ${formatSec(next.gap_to_best)} slower on average` : undefined} />
        )}
        {alt && <Stat label={`Best ${alt.stops}-stop`} value={formatGap(alt.gap_to_best)} sub={`${planName(alt)}, on average`} />}
      </div>
      <p className="mt-6 reading leading-relaxed text-[15px] border-t border-[var(--rule)] pt-5">{data.explanation}</p>
    </section>
  );
}

function OtherPlans({ data }) {
  return (
    <section aria-labelledby="others-title">
      <h2 id="others-title" className="section-title mb-1">Other plans, fastest first</h2>
      <p className="muted text-[13px] mb-3">Plans that only swap the tyre order, and are within {TIE_S} s of each other, are shown once.</p>
      <ol className="flex flex-col">
        {groupMirrors(data.ranked).slice(0, 5).map((r, i) => (
          <li key={r.label + r.stops}
              className="grid grid-cols-[28px_1fr_auto] md:grid-cols-[28px_170px_1fr_80px] items-center gap-x-3 md:gap-x-5 gap-y-2 py-3 border-b border-[var(--rule)]">
            <span className="num muted text-[14px]">{i + 2}</span>
            <div className="min-w-0">
              <PlanLabel plan={r} size={17} className="text-[15px]" />
              {r.reversed && <div className="muted text-[12px]">either order</div>}
            </div>
            <div className="col-span-3 md:col-span-1 row-start-2 md:row-start-auto">
              <StintBar stints={stintsFromPlan(r.compounds, r.pit_laps, data.race_laps)} raceLaps={data.race_laps} height={18} muted />
            </div>
            <span className="num text-right text-[15px] col-start-3 row-start-1 md:col-start-auto md:row-start-auto">
              {r.gap_to_best < TIE_S ? 'tie' : formatGap(r.gap_to_best)}
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}

// Remounted (keyed) for each era and circuit, so a plan typed for one race never carries over to another.
function BuildYourOwn({ era, circuit, raceLaps, allowed, overrides, linked, onRun }) {
  const startPlan = () => (linked
    ? linked.compounds.map((compound, i) => ({ compound, end: i < linked.pit_laps.length ? linked.pit_laps[i] : raceLaps }))
    : [{ compound: allowed[1] || allowed[0], end: Math.round(raceLaps / 2) },
       { compound: allowed[allowed.length - 1], end: raceLaps }]);
  const [stints, setStints] = useState(startPlan);
  const [state, setState] = useState({ loading: false, error: null, data: null });
  const update = (i, patch) => setStints((s) => s.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const run = () => {
    const plan = { compounds: stints.map((s) => s.compound), pit_laps: stints.slice(0, -1).map((s) => Number(s.end)) };
    setState({ loading: true, error: null, data: null });
    simulateStrategy({ era, circuit, ...plan, ...overrides })
      .then((data) => { setState({ loading: false, error: null, data }); onRun(data); })
      .catch((error) => setState({ loading: false, error, data: null }));
  };
  // A shared link with a plan in it opens with that plan already simulated.
  useEffect(() => { if (linked) run(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <section className="panel p-5 md:p-6" aria-labelledby="own-title">
      <h2 id="own-title" className="section-title">Try your own plan</h2>
      <p className="muted text-[14px] reading mt-1">Pick each stint's tyre and the lap you pit on.</p>
      <About>Your plan runs on the same simulated races as the recommendation, so the comparison is like for like.
        Once simulated, it is offered in the head-to-head above.</About>
      <ol className="flex flex-col gap-2 mt-4">
        {stints.map((s, i) => (
          <li key={i} className="flex flex-wrap items-center gap-3">
            <TyreGlyph compound={s.compound} size={22} />
            <span className="muted w-14 text-[13px]">Stint {i + 1}</span>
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
                .map((y, j, arr) => (j === arr.length - 1 ? { ...y, end: raceLaps } : y)))}>Remove stint</button>
            )}
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap gap-2 mt-4">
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
        <div className="mt-6 border-t border-[var(--rule)] pt-5">
          <StintBar stints={stintsFromPlan(state.data.compounds, state.data.pit_laps, raceLaps)} raceLaps={raceLaps}
                    height={30} ruler />
          <div className="grid grid-cols-2 md:grid-cols-3 gap-4 mt-4">
            <Stat label="Expected race time" value={formatRaceTime(state.data.mean)} />
            <Stat label="Vs recommended plan" value={state.data.rank_vs_optimal.gap_to_best < TIE_S ? 'Too close to call'
              : formatGap(state.data.rank_vs_optimal.gap_to_best)} sub={`recommended: ${state.data.rank_vs_optimal.best_label}`} />
            <Stat label="Beats it head-to-head" value={formatPct(state.data.rank_vs_optimal.win_prob_vs_best)}
                  sub="of simulated races" />
          </div>
        </div>
      )}
    </section>
  );
}

const THIN_RACES = 3; // fewer races than this and the measured rates get a caution

function WhatIf({ info, sc, pit, setSc, setPit }) {
  const measured = info.n_races < THIN_RACES ? ` measured in ${info.n_races} ${info.n_races === 1 ? 'race' : 'races'}` : ' measured';
  const scVal = sc ?? info.sc_per_race;
  const pitVal = pit ?? info.pit_loss_s;
  return (
    <section className="panel p-5 md:p-6" aria-labelledby="whatif-title">
      <h2 id="whatif-title" className="section-title">What if</h2>
      <p className="muted text-[14px] reading mt-1">Change the measured conditions and every plan is re-simulated.</p>
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-1 gap-6 mt-4">
        <label className="flex flex-col gap-1">
          <span className="flex justify-between"><span>Safety cars per race</span>
            <span className="num font-semibold">{Number(scVal).toFixed(1)}{sc == null && <span className="muted font-normal">{measured}</span>}</span></span>
          <input type="range" min={0} max={3} step={0.1} value={scVal} onChange={(e) => setSc(Number(e.target.value))} />
        </label>
        <label className="flex flex-col gap-1">
          <span className="flex justify-between"><span>Pit stop time loss</span>
            <span className="num font-semibold">{Number(pitVal).toFixed(1)} s{pit == null && <span className="muted font-normal">{measured}</span>}</span></span>
          <input type="range" min={5} max={60} step={0.5} value={pitVal} onChange={(e) => setPit(Number(e.target.value))} />
        </label>
      </div>
      {(sc != null || pit != null) && (
        <button type="button" className="btn mt-4" onClick={() => { setSc(null); setPit(null); }}>Reset to measured values</button>
      )}
    </section>
  );
}

function Results({ era, circuit, info }) {
  const [params, setParams] = useSearchParams();
  const scen = useMemo(() => readScenario(params, info), [params, info]);
  // Every setting is kept in the URL (replacing, not adding, history entries) so the page can be shared.
  const record = (patch, opts = { replace: true }) => setParams((p) => writeScenario(p, patch), opts);
  const { sc, pit } = scen;
  const setSc = (v) => record({ sc: v });
  const setPit = (v) => record({ pit: v });
  const [own, setOwn] = useState(null);           // your simulated plan, offered in the head-to-head
  useEffect(() => setOwn(null), [era, circuit]);
  const dsc = useDebounced(sc, 350);
  const dpit = useDebounced(pit, 350);
  const overrides = useMemo(() => ({
    ...(dsc != null ? { sc_per_race: dsc } : {}), ...(dpit != null ? { pit_loss_s: dpit } : {}) }), [dsc, dpit]);
  const optimized = useAsync(() => optimize({ era, circuit, ...overrides }), [era, circuit, overrides]);
  // While another circuit's plans load, the last ones stay on screen only if they are for this circuit: sending
  // them to the simulated race or the head-to-head with the new circuit would ask for impossible stops.
  const fresh = optimized.data?.circuit === circuit && optimized.data?.era === era;
  const state = { ...optimized, data: fresh ? optimized.data : null };
  const allowed = ['SOFT', 'MEDIUM', 'HARD'].filter((c) => c in info.max_stint && (!info.allocation || c in info.allocation));
  const races = `${info.n_races} ${info.n_races === 1 ? 'race' : 'races'}`;
  const tab = pickTab(params);
  const busy = `transition-opacity ${state.loading ? 'opacity-60' : ''}`;
  const status = state.error ? <ErrorState error={state.error} onRetry={state.retry} />
    : !state.data && state.loading ? <LoadingState label="Simulating 2,000 races per plan" /> : null;

  return (
    <div className="flex flex-col gap-6">
      <header>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h1 className="text-[40px] md:text-[56px] font-bold leading-[0.95]">{info.name}</h1>
          <CopyLink circuit={circuit} />
        </div>
        <dl className="flex flex-wrap gap-x-8 gap-y-3 mt-4">
          <Fact label="Race distance">{info.race_laps} laps</Fact>
          <Fact label="Pit stop loss">{formatSec(info.pit_loss_s)}</Fact>
          <Fact label="Under a safety car">
            {formatSec(info.pit_loss_sc_s)}
            {info.pit_loss_sc_later_s != null && Math.abs(info.pit_loss_sc_later_s - info.pit_loss_sc_s) >= 0.05 && (
              <span className="muted font-normal text-[14px]" title="A stop once the field is already behind the safety car">
                {', then '}{formatSec(info.pit_loss_sc_later_s)}</span>
            )}
          </Fact>
          <Fact label={`Safety cars per race (${races})`}>{info.sc_per_race.toFixed(1)}</Fact>
          {passLine(info.pass_needs_s) && (
            <Fact label="To pass here">
              <span title="The pace edge that gives an even chance of a pass within 5 laps from half a second behind">
                {passLine(info.pass_needs_s)}</span>
            </Fact>
          )}
          {info.allocation && (
            <Fact label="Tyre allocation">
              {['SOFT', 'MEDIUM', 'HARD'].filter((c) => info.allocation[c]).map((c) => (
                <span key={c} className="inline-flex items-center gap-1 mr-2"><TyreGlyph compound={c} size={16} />{info.allocation[c]}</span>
              ))}
            </Fact>
          )}
        </dl>
        {info.n_races < THIN_RACES && (
          <p className="mt-4 text-[14px] reading border-l-2 border-[var(--rule-strong)] pl-3" role="note">
            Measured from {races} only, so treat the pit loss and safety-car rate as rough: a single race can easily
            have no safety car, or three. {info.sc_per_race < 0.05
              ? 'With none measured, the plans assume a clean race; try the safety-car slider under What if to see how that changes them.'
              : 'Try the What if sliders beside the plan to see how much it depends on them.'}
          </p>
        )}
      </header>

      <Welcome onWatch={() => record({ tab: 'watch' })} />
      <LabTabs tab={tab} onTab={(id) => record({ tab: id })} panels={{
        plan: (
          <>
            <div className="grid grid-cols-1 xl:grid-cols-[1fr_320px] gap-6 items-start">
              <div className="min-w-0">
                {status}
                {state.data && <div className={busy}><Recommendation data={state.data} /></div>}
              </div>
              <div className="xl:sticky xl:top-[124px]">
                <WhatIf info={info} sc={sc} pit={pit} setSc={setSc} setPit={setPit} />
              </div>
            </div>
            {state.data && (
              <div className={`flex flex-col gap-8 ${busy}`}>
                <OtherPlans data={state.data} />
                <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
                  <section className="panel p-5" aria-labelledby="dist-title">
                    <h2 id="dist-title" className="section-title">How the top plans finish</h2>
                    <p className="muted text-[13px] mb-3 mt-1">Share of simulated races by finishing time. Safety cars, tyre wear
                      uncertainty and lap-to-lap noise spread the outcomes.</p>
                    <DistributionChart ranked={state.data.ranked} n={state.data.n_simulations} />
                  </section>
                  <section className="panel p-5" aria-labelledby="trace-title">
                    <h2 id="trace-title" className="section-title">Average lap time through the race</h2>
                    <p className="muted text-[13px] mb-3 mt-1">Laps get quicker as fuel burns off and slower as tyres wear;
                      safety-car laps lift the average.</p>
                    <LapTrace ranked={state.data.ranked} raceLaps={state.data.race_laps} />
                  </section>
                </div>
              </div>
            )}
          </>
        ),
        watch: state.data ? (
          <div className={busy}>
            <SampleRace era={era} circuit={circuit} ranked={state.data.ranked} overrides={overrides} active={tab === 'watch'}
                        race={scen.race} onRace={(race, opts) => record({ race }, opts)} />
          </div>
        ) : status,
        compare: (
          <>
            {status}
            {state.data && (
              <div className={busy}>
                <HeadToHead era={era} circuit={circuit} ranked={state.data.ranked} own={own} overrides={overrides}
                            pair={scen.vs} onPair={(vs) => record({ vs })} />
              </div>
            )}
            <BuildYourOwn key={`${era}/${circuit}`} era={era} circuit={circuit} raceLaps={info.race_laps} allowed={allowed}
                          overrides={overrides} linked={scen.plan}
                          onRun={(plan) => { setOwn(plan); record({ plan }); }} />
          </>
        ),
        craft: (
          <>
            {state.data
              ? <Traffic key={`tr-${era}/${circuit}`} era={era} circuit={circuit} ranked={state.data.ranked} />
              : status}
            <Undercut key={`uc-${era}/${circuit}`} era={era} circuit={circuit} raceLaps={info.race_laps} allowed={allowed} />
          </>
        ),
      }} />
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
    const next = clearScenario(params);   // what-ifs, plans and the race shown belong to one circuit
    next.set('circuit', id);
    setParams(next);
  };
  if (erasError) return <ErrorState error={erasError} onRetry={retryEras} />;
  if (circuits.error) return <ErrorState error={circuits.error} onRetry={circuits.retry} />;
  if (!era || (!circuits.data && circuits.loading)) return <LoadingState label="Loading circuits" />;
  const items = list.map((c) => ({ id: c.id, title: c.name,
                                   sub: `${c.country}, ${c.n_races} ${c.n_races === 1 ? 'race' : 'races'} of data` }));
  return (
    <RailLayout label="Circuit" items={items} value={selected?.id} onChange={choose}>
      {selected && <Results era={era} circuit={selected.id} info={selected} />}
    </RailLayout>
  );
}

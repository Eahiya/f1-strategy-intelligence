import React, { useState } from 'react';
import { getPace, raceField, rankField, useAsync } from '../api';
import { planName } from '../theme';
import { fieldBody, lossLine, placeLine, rankBody, rankNote, seatOptions } from '../traffic';
import { PlanLabel } from './Tyre';
import About from './About';

export default function Traffic({ era, circuit, ranked }) {
  const plans = ranked.slice(0, 3);
  const [pick, setPick] = useState(0);
  const [start, setStart] = useState(10);
  const [driver, setDriver] = useState('');
  const [state, setState] = useState({ loading: false, error: null, data: null });
  const [rank, setRank] = useState({ loading: false, error: null, data: null });
  const pace = useAsync(() => getPace(era).catch(() => null), [era]);
  const seats = seatOptions(pace.data);
  const cars = Math.max(seats.length, 20);
  const run = () => {
    setState({ loading: true, error: null, data: null });
    raceField(fieldBody(era, circuit, plans[pick], start, driver))
      .then((data) => setState({ loading: false, error: null, data }))
      .catch((error) => setState({ loading: false, error, data: null }));
  };
  const runRank = () => {
    setRank({ loading: true, error: null, data: null });
    rankField(rankBody(era, circuit, start, driver))
      .then((data) => setRank({ loading: false, error: null, data }))
      .catch((error) => setRank({ loading: false, error, data: null }));
  };
  const d = state.data;
  const busy = state.loading || rank.loading;
  return (
    <section className="panel p-5 md:p-6" aria-labelledby="traffic-title">
      <h2 id="traffic-title" className="section-title">Race the field</h2>
      <p className="muted text-[14px] reading mt-1">Run your plan against a full grid and see where you finish.</p>
      <About>The Plan tab assumes an empty track. Here your plan races a full grid: the other cars run the strategies
        their drivers used here last time, at this season's race pace, and anyone stuck behind a slower car has to
        pass it at this circuit's measured rate.</About>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5 mt-4 text-[14px]">
        <label className="flex flex-col gap-1">
          <span>Your plan</span>
          <select value={pick} onChange={(e) => setPick(Number(e.target.value))}>
            {plans.map((p, i) => <option key={planName(p)} value={i}>{planName(p)}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          <span>Start from grid slot</span>
          <input className="field w-24 num" type="number" min={1} max={cars} value={start}
                 onChange={(e) => setStart(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1">
          <span>Your car</span>
          <select value={driver} onChange={(e) => setDriver(e.target.value)}>
            <option value="">a midfield car</option>
            {seats.map((s) => <option key={s.driver} value={s.driver}>{s.driver} ({s.team})</option>)}
          </select>
        </label>
      </div>
      <div className="flex flex-wrap gap-3 mt-4">
        <button type="button" className="btn btn-primary" onClick={run} disabled={busy || !plans.length}>
          {state.loading ? 'Simulating…' : 'Race the field'}
        </button>
        <button type="button" className="btn" onClick={runRank} disabled={busy}>
          {rank.loading ? 'Simulating…' : 'Rank the top plans from this slot'}
        </button>
      </div>
      {rank.error && <div className="mt-4 text-[var(--bad)]" role="alert">{rank.error.message}</div>}
      {rank.data && <Ranking data={rank.data} />}
      {state.error && <div className="mt-4 text-[var(--bad)]" role="alert">{state.error.message}</div>}
      {d && (
        <div className="mt-6 border-t border-[var(--rule)] pt-5 flex flex-col gap-3">
          <div className="flex items-center gap-3">
            <PlanLabel plan={{ ...d.plan, stops: d.plan.pit_laps.length }} size={22} className="text-[20px]" />
            <span className="muted">from slot {d.start} of {d.cars}</span>
          </div>
          <p className="text-[22px] display" data-testid="traffic-place">{placeLine(d.position)}</p>
          <p className="text-[15px]">{lossLine(d.traffic_loss_s)}.</p>
          <p className="muted text-[13px] reading">
            Over 300 simulated races{d.field.pace_from ? `, with ${d.field.pace_from} race pace` : ', with every car equally quick'}
            {d.field.plans_from ? ` and ${d.field.plans_from.plans} real plans from the last dry race here` : ''}.
            Behind a safety car the field closes up; first-lap place changes are not modelled.
          </p>
        </div>
      )}
    </section>
  );
}

function Ranking({ data }) {
  const rows = data.ranked;
  return (
    <div className="mt-6 border-t border-[var(--rule)] pt-5">
      <table className="w-full text-[14px]" data-testid="traffic-ranking">
        <caption className="text-left font-semibold mb-1">
          The {rows.length} quickest plans, raced from slot {data.start} of {data.cars}
        </caption>
        <thead>
          <tr className="muted text-[13px] text-left">
            <th className="font-normal py-1">Plan</th>
            <th className="font-normal py-1 text-right">Finishing place</th>
            <th className="font-normal py-1 text-right hidden md:table-cell">Lost in traffic</th>
            <th className="font-normal py-1 text-right">On an empty track</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label + r.pit_laps.join('-')} className="border-t border-[var(--rule)]">
              <td className="py-1.5"><PlanLabel plan={r} size={16} /></td>
              <td className="py-1.5 text-right num font-semibold">P{r.position.mean.toFixed(1)}</td>
              <td className="py-1.5 text-right num muted hidden md:table-cell">{Math.round(r.traffic_loss_s.mean)} s</td>
              <td className="py-1.5 text-right num muted">
                {r.time_rank === 1 ? 'quickest' : `#${r.time_rank}, +${r.gap_to_best.toFixed(1)} s`}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="text-[15px] mt-3">{rankNote(rows)}</p>
    </div>
  );
}

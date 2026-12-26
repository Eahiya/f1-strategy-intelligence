import React, { useState } from 'react';
import { getPace, raceField, useAsync } from '../api';
import { planName } from '../theme';
import { fieldBody, lossLine, placeLine, seatOptions } from '../traffic';
import { PlanLabel } from './Tyre';

export default function Traffic({ era, circuit, ranked }) {
  const plans = ranked.slice(0, 3);
  const [pick, setPick] = useState(0);
  const [start, setStart] = useState(10);
  const [driver, setDriver] = useState('');
  const [state, setState] = useState({ loading: false, error: null, data: null });
  const pace = useAsync(() => getPace(era).catch(() => null), [era]);
  const seats = seatOptions(pace.data);
  const cars = Math.max(seats.length, 20);
  const run = () => {
    setState({ loading: true, error: null, data: null });
    raceField(fieldBody(era, circuit, plans[pick], start, driver))
      .then((data) => setState({ loading: false, error: null, data }))
      .catch((error) => setState({ loading: false, error, data: null }));
  };
  const d = state.data;
  return (
    <section className="panel p-5 md:p-6" aria-labelledby="traffic-title">
      <h2 id="traffic-title" className="section-title">Race the field</h2>
      <p className="muted text-[14px] reading mt-1">The plans above assume an empty track. Here your plan races a full
        grid: the other cars run the strategies their drivers used here last time, at this season's race pace, and
        anyone stuck behind a slower car has to pass it at this circuit's measured rate.</p>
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
      <button type="button" className="btn btn-primary mt-4" onClick={run} disabled={state.loading || !plans.length}>
        {state.loading ? 'Simulating…' : 'Race the field'}
      </button>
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
            First-lap place changes and the field bunching behind a safety car are not modelled.
          </p>
        </div>
      )}
    </section>
  );
}

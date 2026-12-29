import React, { useState } from 'react';
import { getPace, undercut, useAsync } from '../api';
import { COMPOUND_NAMES, formatPct } from '../theme';
import { checkLine, correctionLine, coverLabel, paceFromTeams, undercutBody } from '../undercut';
import { TyreGlyph } from './Tyre';
import About from './About';

function CarInputs({ who, value, allowed, onChange }) {
  const set = (patch) => onChange({ ...value, ...patch });
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="font-semibold mb-1">{who === 'you' ? 'Your car (behind)' : 'Their car (ahead)'}</legend>
      <div className="flex flex-wrap items-center gap-2 text-[14px]">
        <TyreGlyph compound={value.compound} size={20} />
        <select value={value.compound} onChange={(e) => set({ compound: e.target.value })}
                aria-label={`${who === 'you' ? 'Your' : 'Their'} tyres now`}>
          {allowed.map((c) => <option key={c} value={c}>{COMPOUND_NAMES[c]}</option>)}
        </select>
        <label className="flex items-center gap-2">
          <input className="field w-16 num" type="number" min={0} max={70} value={value.age}
                 onChange={(e) => set({ age: e.target.value })} />
          laps old
        </label>
      </div>
      <label className="flex flex-wrap items-center gap-2 text-[14px]">
        then fits
        <select value={value.next} onChange={(e) => set({ next: e.target.value })}
                aria-label={`${who === 'you' ? 'Your' : 'Their'} new tyres`}>
          {allowed.map((c) => <option key={c} value={c}>{COMPOUND_NAMES[c]}</option>)}
        </select>
      </label>
    </fieldset>
  );
}

function Options({ kind, rows, lap }) {
  return (
    <table className="w-full text-[14px] mt-2">
      <caption className="text-left font-semibold mb-1">
        {kind === 'undercut' ? 'Undercut: you pit first' : 'Overcut: they pit first, you stay out'}
      </caption>
      <thead>
        <tr className="muted text-[13px] text-left">
          <th className="font-normal py-1">Stops</th>
          <th className="font-normal py-1 text-right">You're ahead after both stops</th>
          <th className="font-normal py-1 text-right">Ahead at the flag</th>
          <th className="font-normal py-1 text-right hidden md:table-cell">Typical margin</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.cover_laps} className="border-t border-[var(--rule)]">
            <td className="py-1.5">{coverLabel(kind, r.cover_laps, lap)}</td>
            <td className="py-1.5 text-right num font-semibold">{formatPct(r.ahead_after_stops)}</td>
            <td className="py-1.5 text-right num font-semibold">{formatPct(r.ahead_at_flag)}</td>
            <td className="py-1.5 text-right num muted hidden md:table-cell">
              {r.margin_s.p50 >= 0 ? `${r.margin_s.p50.toFixed(1)} s ahead` : `${(-r.margin_s.p50).toFixed(1)} s behind`}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function Undercut({ era, circuit, raceLaps, allowed }) {
  const startLap = Math.max(2, Math.round(raceLaps * 0.35));
  const soft = allowed[0];
  const hard = allowed[allowed.length - 1];
  const [s, setS] = useState({
    lap: startLap, gap: 1.5, pace: 0,
    you: { compound: allowed[1] || soft, age: startLap - 1, next: hard },
    them: { compound: allowed[1] || soft, age: startLap - 1, next: hard },
  });
  const [teams, setTeams] = useState({ you: '', them: '' });
  const [state, setState] = useState({ loading: false, error: null, data: null });
  const pace = useAsync(() => getPace(era).catch(() => null), [era]);
  const teamList = (pace.data?.teams || []).map((t) => t.team);
  const pickTeam = (who, team) => {
    const next = { ...teams, [who]: team };
    setTeams(next);
    const d = paceFromTeams(pace.data, next.you, next.them);
    if (d != null) setS((x) => ({ ...x, pace: Math.round(d * 100) / 100 }));
  };
  const run = () => {
    setState({ loading: true, error: null, data: null });
    undercut(undercutBody(era, circuit, s))
      .then((data) => setState({ loading: false, error: null, data }))
      .catch((error) => setState({ loading: false, error, data: null }));
  };
  const d = state.data;
  return (
    <section className="panel p-5 md:p-6" aria-labelledby="undercut-title">
      <h2 id="undercut-title" className="section-title">Undercut or overcut?</h2>
      <p className="muted text-[14px] reading mt-1">You're right behind a car. Pit first to jump it, or stay out?</p>
      <About>Pit first and use new tyres to jump it, or stay out and let it pit into your path? Each answer runs 2,000
        green-flag races between the two cars, with this circuit's tyre wear, pit loss and how hard it is to pass here.</About>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-5 mt-4">
        <label className="flex flex-col gap-1 text-[14px]">
          <span>First stop on lap</span>
          <input className="field w-24 num" type="number" min={1} max={raceLaps - 5} value={s.lap}
                 onChange={(e) => setS({ ...s, lap: e.target.value })} />
        </label>
        <label className="flex flex-col gap-1 text-[14px]">
          <span className="flex justify-between"><span>Gap to the car ahead</span>
            <span className="num font-semibold">{Number(s.gap).toFixed(1)} s</span></span>
          <input type="range" min={0.2} max={8} step={0.1} value={s.gap}
                 onChange={(e) => setS({ ...s, gap: Number(e.target.value) })} />
        </label>
        <CarInputs who="you" value={s.you} allowed={allowed} onChange={(you) => setS({ ...s, you })} />
        <CarInputs who="them" value={s.them} allowed={allowed} onChange={(them) => setS({ ...s, them })} />
        <div className="flex flex-col gap-1 text-[14px] md:col-span-2">
          <span className="flex justify-between"><span>How much quicker you are on the same tyres</span>
            <span className="num font-semibold">{Number(s.pace) >= 0 ? '+' : '−'}{Math.abs(Number(s.pace)).toFixed(2)} s/lap</span></span>
          <input type="range" min={-1} max={1} step={0.05} value={s.pace} aria-label="Your pace advantage, seconds per lap"
                 onChange={(e) => { setTeams({ you: '', them: '' }); setS({ ...s, pace: Number(e.target.value) }); }} />
          {teamList.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 mt-1 muted">
              Or from Team Pace ({pace.data.season}):
              <select value={teams.you} onChange={(e) => pickTeam('you', e.target.value)} aria-label="Your team">
                <option value="">your team</option>
                {teamList.map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
              against
              <select value={teams.them} onChange={(e) => pickTeam('them', e.target.value)} aria-label="Their team">
                <option value="">their team</option>
                {teamList.map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
            </div>
          )}
        </div>
      </div>
      <button type="button" className="btn btn-primary mt-4" onClick={run} disabled={state.loading}>
        {state.loading ? 'Simulating…' : 'Compare the options'}
      </button>
      {state.error && <div className="mt-4 text-[var(--bad)]" role="alert">{state.error.message}</div>}
      {d && (
        <div className="mt-6 border-t border-[var(--rule)] pt-5 flex flex-col gap-5">
          <Options kind="undercut" rows={d.undercut} lap={d.lap} />
          <Options kind="overcut" rows={d.overcut} lap={d.lap} />
          <p className="muted text-[13px] reading">
            "At the flag" lets the car behind pass on track when it is within a second and quicker, at this circuit's
            measured rate{d.passing.close_laps > 0 ? ` (${d.passing.passes} ${d.passing.passes === 1 ? 'pass' : 'passes'} in ${d.passing.close_laps} close laps)` : ''}.
            No safety cars here: they reshuffle stops for everyone. {correctionLine(d.correction)} {checkLine(d.check.undercuts)}
          </p>
        </div>
      )}
    </section>
  );
}

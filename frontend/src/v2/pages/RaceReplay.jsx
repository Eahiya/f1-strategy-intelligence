import React from 'react';
import { useSearchParams } from 'react-router-dom';
import { getRaces, getReplay, useAsync } from '../api';
import { useEra } from '../components/AppShell';
import RailLayout from '../components/Rail';
import StintBar, { PERIOD_NAMES, lapSpan, stintsFromPlan } from '../components/StintBar';
import { AsyncView, ErrorState, LoadingState } from '../components/States';
import { PlanLabel } from '../components/Tyre';

function Verdict({ label, value, good, sub }) {
  return (
    <div className="panel p-4 md:p-5">
      <div className="muted text-[13px]">{label}</div>
      <div className="num text-[26px] font-semibold leading-tight flex items-center gap-2">
        {good != null && (
          <span className={`inline-block w-2.5 h-2.5 rounded-full ${good ? 'bg-[var(--good)]' : 'bg-[var(--bad)]'}`} aria-hidden="true" />
        )}
        {value}
      </div>
      {sub && <div className="muted text-[12px] mt-1">{sub}</div>}
    </div>
  );
}

const TRACK_FILL = { SC: '#d9dde1', VSC: 'transparent', RED: 'var(--bad)' };

/** One row naming each safety car, virtual safety car and red flag, on the same lap scale as the stint bars. */
function TrackRow({ periods, raceLaps }) {
  return (
    <div className="relative h-[22px] w-full rounded-[2px] bg-[var(--rule)]">
      {periods.map((p, i) => {
        const laps = p.first === p.last ? `lap ${p.first}` : `laps ${p.first}-${p.last}`;
        const fits = (p.last - p.first + 1) / raceLaps >= 0.06;
        const room = ((periods[i + 1]?.first ?? raceLaps + 1) - p.last - 1) / raceLaps >= 0.1;
        return (
          <React.Fragment key={`${p.kind}-${p.first}`}>
            <span title={`${PERIOD_NAMES[p.kind]}, ${laps}`}
                  className="absolute top-0 bottom-0 flex items-center justify-center rounded-[2px] text-[11px] font-bold num overflow-hidden"
                  style={{ ...lapSpan(p.first, p.last, raceLaps), minWidth: 4, background: TRACK_FILL[p.kind],
                           color: p.kind === 'VSC' ? 'var(--text)' : '#0e1114',
                           border: p.kind === 'VSC' ? '1px dashed var(--text)' : 'none' }}>
              {fits ? p.kind : ''}
            </span>
            {!fits && room && (
              <span aria-hidden="true" className="absolute top-0 bottom-0 flex items-center pl-1 text-[11px] font-bold num muted"
                    style={{ left: `${(100 * p.last) / raceLaps}%` }}>{p.kind}</span>
            )}
          </React.Fragment>
        );
      })}
    </div>
  );
}

/** Sentences like "6 of the top ten pitted under the safety car (laps 18-20)." for periods drivers pitted in. */
function pitsUnder(periods, drivers) {
  return periods.map((p) => {
    const n = drivers.filter((a) => a.stints.slice(0, -1).some((s) => s.last >= p.first - 1 && s.last <= p.last)).length;
    if (!n || p.kind === 'RED') return null;
    const laps = p.first === p.last ? `lap ${p.first}` : `laps ${p.first}-${p.last}`;
    return `${n} of the top ten pitted under the ${PERIOD_NAMES[p.kind].toLowerCase()} (${laps}).`;
  }).filter(Boolean);
}

function Replay({ season, round }) {
  const state = useAsync(() => getReplay(season, round), [season, round]);
  return (
    <AsyncView state={state} label="Loading race">
      {(r) => {
        const raceLaps = Math.max(...r.actual_top10.flatMap((a) => a.stints.map((s) => s.last)),
                                  (r.recommended.pit_laps.at(-1) || 0) + 1);
        const modelStints = stintsFromPlan(r.recommended.compounds, r.recommended.pit_laps, raceLaps);
        const nStops = (a) => a.stints.length - 1;
        const periods = r.neutralised || [];
        const pitNotes = pitsUnder(periods, r.actual_top10);
        const shown = r.actual_top10.length;
        return (
          <div className="flex flex-col gap-8">
            <header>
              <div className="muted num text-[15px]">{r.season}, round {r.round}</div>
              <h1 className="text-[40px] md:text-[56px] font-bold leading-[0.95]">{r.name}</h1>
              <p className="muted mt-3 reading">
                The model was refitted with this race left out, then asked for the best plan. Below it are the
                strategies the top ten finishers actually ran.
              </p>
            </header>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <Verdict label="Number of stops" value={r.stop_match ? 'Matches' : 'Differs'} good={r.stop_match}
                       sub={`model ${r.recommended.stops}, most of the top ten ${r.actual_stops_mode ?? '–'}`} />
              <Verdict label="First stop" value={r.first_stop_error == null ? '–' : `${r.first_stop_error.toFixed(0)} laps apart`}
                       sub={`model lap ${r.recommended.pit_laps[0] ?? '–'}, top-ten median lap ${r.actual_first_stop_median ?? '–'}`} />
              <Verdict label="Tyre wear error" value={r.lap_mae == null ? '–' : `${r.lap_mae.toFixed(2)} s`}
                       sub="mean absolute, per lap within a stint" />
            </div>
            <section className="panel p-5 md:p-6" aria-labelledby="strats-title">
              <h2 id="strats-title" className="section-title mb-1">Model plan against the top ten</h2>
              <p className="muted text-[13px] mb-4 reading">
                {periods.length
                  ? 'Hatched laps ran under a safety car (SC), virtual safety car (VSC) or red flag. The model plans without knowing when they will come.'
                  : 'This race ran without a safety car, virtual safety car or red flag.'}
                {pitNotes.length > 0 && <> <span className="text-[var(--text)]">{pitNotes.join(' ')}</span></>}
              </p>
              {periods.length > 0 && (
                <div className="grid grid-cols-[96px_1fr] md:grid-cols-[200px_1fr] items-center gap-x-4 mb-3">
                  <div className="text-[13px] muted">Track</div>
                  <TrackRow periods={periods} raceLaps={raceLaps} />
                </div>
              )}
              <div className="grid grid-cols-[96px_1fr] md:grid-cols-[200px_1fr] items-start gap-x-4">
                <div className="pt-[6px]">
                  <div className="font-semibold">Model</div>
                  <PlanLabel plan={r.recommended} size={15} className="text-[13px] muted" />
                </div>
                <StintBar stints={modelStints} raceLaps={raceLaps} height={32} ruler periods={periods} />
              </div>
              <ol className="mt-3 border-t border-[var(--rule)]">
                {r.actual_top10.map((a) => (
                  <li key={a.driver} className="grid grid-cols-[96px_1fr] md:grid-cols-[200px_1fr] items-center gap-x-4 py-[7px] border-b border-[var(--rule)] last:border-b-0">
                    <div className="text-[14px] flex items-baseline gap-2 min-w-0">
                      <span className="num muted w-7 shrink-0">P{a.finish_pos}</span>
                      <span className="font-semibold">{a.driver}</span>
                      <span className="muted text-[12px] truncate hidden md:inline">{a.team}</span>
                      <span className={`num text-[12px] ml-auto shrink-0 hidden md:inline ${
                        nStops(a) === r.recommended.stops ? 'text-[var(--good)]' : 'muted'}`}>{nStops(a)}-stop</span>
                    </div>
                    <StintBar stints={a.stints} raceLaps={raceLaps} height={18} muted periods={periods} />
                  </li>
                ))}
              </ol>
              {!shown && <p className="muted mt-3">No top-ten strategies were recorded for this race.</p>}
              {shown > 0 && shown < 10 && (
                <p className="muted text-[13px] mt-3">
                  {10 - shown} of the top ten {10 - shown === 1 ? 'is' : 'are'} missing: the timing feed has no usable
                  lap record for {10 - shown === 1 ? 'that driver' : 'those drivers'}.
                </p>
              )}
            </section>
          </div>
        );
      }}
    </AsyncView>
  );
}

export default function RaceReplay() {
  const { era, erasError, retryEras } = useEra();
  const [params, setParams] = useSearchParams();
  const races = useAsync(() => (era ? getRaces(era) : Promise.resolve(null)), [era]);
  const all = races.data || [];
  const usable = all.filter((r) => !r.excluded_reason);
  const latest = usable.at(-1);
  const asked = params.get('race');
  const known = usable.some((r) => `${r.season}-${r.round}` === asked);
  const current = known ? asked : (latest ? `${latest.season}-${latest.round}` : null);
  const [season, round] = current ? current.split('-').map(Number) : [null, null];
  if (erasError) return <ErrorState error={erasError} onRetry={retryEras} />;
  if (races.error) return <ErrorState error={races.error} onRetry={races.retry} />;
  if (!era || (!races.data && races.loading)) return <LoadingState label="Loading races" />;
  const items = [...all].sort((a, b) => b.season - a.season || a.round - b.round).map((r) => ({
    id: `${r.season}-${r.round}`, title: `R${r.round} ${r.name}`, group: String(r.season),
    badge: r.stop_match ? 'stops match' : 'differs', disabled: !!r.excluded_reason, disabledNote: r.excluded_reason,
  }));
  return (
    <RailLayout label="Race" items={items} value={current}
                onChange={(id) => { const n = new URLSearchParams(params); n.set('race', id); setParams(n); }}>
      {season && <Replay season={season} round={round} />}
    </RailLayout>
  );
}

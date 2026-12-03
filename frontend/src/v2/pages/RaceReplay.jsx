import React from 'react';
import { useSearchParams } from 'react-router-dom';
import { getRaces, getReplay, useAsync } from '../api';
import { useEra } from '../components/AppShell';
import StintBar, { stintsFromPlan } from '../components/StintBar';
import { AsyncView, ErrorState, LoadingState } from '../components/States';
import { planName } from '../theme';

function RaceList({ races, value, onChange }) {
  const seasons = [...new Set(races.map((r) => r.season))].sort((a, b) => b - a);
  return (
    <div className="flex flex-col gap-4 max-h-[75vh] overflow-y-auto pr-1">
      {seasons.map((s) => (
        <div key={s}>
          <h2 className="text-[16px] font-semibold mb-1">{s}</h2>
          <ul className="flex flex-col">
            {races.filter((r) => r.season === s).map((r) => {
              const id = `${r.season}-${r.round}`;
              const disabled = !!r.excluded_reason;
              return (
                <li key={id}>
                  <button type="button" disabled={disabled} onClick={() => onChange(id)}
                          title={disabled ? `Not evaluated: ${r.excluded_reason}` : undefined}
                          className={`w-full text-left px-3 py-1.5 rounded-md border-l-2 flex justify-between gap-2 ${
                            id === value ? 'border-[var(--red)] bg-[var(--panel-2)]' : 'border-transparent hover:bg-[var(--panel-2)]'
                          } ${disabled ? 'opacity-40 cursor-not-allowed' : ''}`}>
                    <span><span className="muted num mr-2">R{r.round}</span>{r.name}</span>
                    <span className="text-[12px] muted">{disabled ? r.excluded_reason : r.stop_match ? 'match' : 'differs'}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </div>
  );
}

function Replay({ season, round }) {
  const state = useAsync(() => getReplay(season, round), [season, round]);
  return (
    <AsyncView state={state} label="Loading race">
      {(r) => {
        const raceLaps = r.actual_top10[0]?.stints.reduce((a, s) => a + s.laps, 0)
          || r.recommended.pit_laps[r.recommended.pit_laps.length - 1] + 10;
        return (
          <div className="flex flex-col gap-6">
            <header>
              <h1 className="text-[36px] md:text-[48px] font-bold leading-none">{r.season} {r.name}</h1>
              <p className="muted mt-2 reading">
                The model was refitted without this race, then asked for the best plan. Below it are the strategies
                the top ten finishers actually ran.
              </p>
            </header>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div className="panel p-4">
                <div className="muted text-[13px]">Stop count</div>
                <div className="num text-[24px] font-semibold">
                  {r.stop_match ? 'Matches' : 'Differs'}
                </div>
                <div className="muted text-[12px]">model {r.recommended.stops}, most of the top ten {r.actual_stops_mode ?? '–'}</div>
              </div>
              <div className="panel p-4">
                <div className="muted text-[13px]">First stop</div>
                <div className="num text-[24px] font-semibold">
                  {r.first_stop_error == null ? '–' : `${r.first_stop_error.toFixed(0)} laps apart`}
                </div>
                <div className="muted text-[12px]">model lap {r.recommended.pit_laps[0]}, field median {r.actual_first_stop_median ?? '–'}</div>
              </div>
              <div className="panel p-4">
                <div className="muted text-[13px]">Tyre wear error</div>
                <div className="num text-[24px] font-semibold">{r.lap_mae == null ? '–' : `${r.lap_mae.toFixed(2)} s`}</div>
                <div className="muted text-[12px]">mean absolute, per lap within a stint</div>
              </div>
            </div>
            <section className="panel p-5 flex flex-col gap-3">
              <div className="grid grid-cols-[110px_1fr] md:grid-cols-[180px_1fr] items-center gap-3">
                <div>
                  <div className="font-semibold text-[var(--text)]">Model</div>
                  <div className="muted text-[12px]">{planName(r.recommended)}</div>
                </div>
                <StintBar stints={stintsFromPlan(r.recommended.compounds, r.recommended.pit_laps, raceLaps)} raceLaps={raceLaps} height={26} ticks />
              </div>
              <div className="border-t border-[var(--rule)] my-1" />
              {r.actual_top10.map((a) => (
                <div key={a.driver} className="grid grid-cols-[110px_1fr] md:grid-cols-[180px_1fr] items-center gap-3">
                  <div className="text-[14px]"><span className="num muted mr-2">P{a.finish_pos}</span>{a.driver}
                    <span className="muted text-[12px] hidden md:inline"> {a.team}</span></div>
                  <StintBar stints={a.stints} raceLaps={raceLaps} height={18} />
                </div>
              ))}
              {!r.actual_top10.length && <p className="muted">No lead-lap top-ten finishers recorded for this race.</p>}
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
  const list = (races.data || []).filter((r) => !r.excluded_reason);
  const current = params.get('race') || (list.length ? `${list[list.length - 1].season}-${list[list.length - 1].round}` : null);
  const [season, round] = current ? current.split('-').map(Number) : [null, null];
  if (erasError) return <ErrorState error={erasError} onRetry={retryEras} />;
  if (!era) return <LoadingState />;
  return (
    <div className="grid grid-cols-1 lg:grid-cols-[280px_1fr] gap-6 lg:gap-8">
      <AsyncView state={races} label="Loading races">
        {(rs) => <RaceList races={rs} value={current}
                           onChange={(id) => { const n = new URLSearchParams(params); n.set('race', id); setParams(n); }} />}
      </AsyncView>
      <div className="min-w-0">{season && <Replay season={season} round={round} />}</div>
    </div>
  );
}

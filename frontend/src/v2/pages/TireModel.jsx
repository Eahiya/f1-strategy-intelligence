import React, { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { getCircuits, getDegradation, useAsync } from '../api';
import { useEra } from '../components/AppShell';
import CircuitPicker from '../components/CircuitPicker';
import DegradationChart from '../components/DegradationChart';
import { AsyncView, ErrorState, LoadingState } from '../components/States';
import { COMPOUND_COLORS, COMPOUND_NAMES } from '../theme';

function CompoundFacts({ label, c, era }) {
  const pooled = Math.round((1 - c.weight_local) * 100);
  return (
    <div className="panel p-4">
      <div className="flex items-center gap-2">
        <span className="w-3 h-3 rounded-full" style={{ background: COMPOUND_COLORS[label] }} />
        <h3 className="text-[18px] font-semibold">{COMPOUND_NAMES[label]}{c.grade ? ` (${c.grade})` : ''}</h3>
      </div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 mt-3 text-[14px]">
        <dt className="muted">Wear per lap</dt><dd className="num">{c.params.b1.toFixed(3)} s</dd>
        <dt className="muted">Extra after the cliff</dt><dd className="num">{c.params.b2.toFixed(3)} s/lap</dd>
        <dt className="muted">Cliff at</dt><dd className="num">{c.params.breakpoint} laps</dd>
        <dt className="muted">Pace vs medium, new</dt><dd className="num">{c.params.offset > 0 ? '+' : ''}{c.params.offset.toFixed(2)} s</dd>
      </dl>
      <p className="muted text-[13px] mt-3">
        {c.n_stints
          ? `${c.n_stints} stints here. The estimate is ${pooled}% pooled toward the ${era} average for ${c.pooled_toward}.`
          : `No stints on this tyre here, so the ${era} average for ${c.pooled_toward} is used.`}
      </p>
    </div>
  );
}

function Curves({ era, circuit }) {
  const state = useAsync(() => getDegradation(era, circuit), [era, circuit]);
  const [shown, setShown] = useState(['SOFT', 'MEDIUM', 'HARD']);
  useEffect(() => setShown(['SOFT', 'MEDIUM', 'HARD']), [circuit]);
  return (
    <AsyncView state={state} label="Loading tyre model">
      {(d) => {
        const labels = Object.keys(d.compounds);
        return (
          <div className="flex flex-col gap-6">
            <header>
              <h1 className="text-[40px] md:text-[52px] font-bold leading-none">{d.name}</h1>
              <p className="muted mt-2 reading">
                Lines are the fitted wear curves with an 80% band from re-sampling races. Dots are real clean laps,
                fuel-corrected and aligned to the curve at the start of each stint.
              </p>
            </header>
            <div className="flex flex-wrap gap-2" role="group" aria-label="Tyres shown">
              {labels.map((l) => (
                <button key={l} type="button" aria-pressed={shown.includes(l)}
                        className={`btn flex items-center gap-2 ${shown.includes(l) ? '' : 'opacity-50'}`}
                        onClick={() => setShown((s) => (s.includes(l) ? s.filter((x) => x !== l) : [...s, l]))}>
                  <span className="w-3 h-3 rounded-full" style={{ background: COMPOUND_COLORS[l] }} />
                  {COMPOUND_NAMES[l]}
                </button>
              ))}
            </div>
            <section className="panel p-4 md:p-5">
              {shown.some((l) => d.compounds[l]) ? <DegradationChart compounds={d.compounds} shown={shown} />
                : <p className="muted py-10">Pick at least one tyre to show its curve.</p>}
            </section>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {labels.map((l) => <CompoundFacts key={l} label={l} c={d.compounds[l]} era={era} />)}
            </div>
          </div>
        );
      }}
    </AsyncView>
  );
}

export default function TireModel() {
  const { era, erasError, retryEras } = useEra();
  const [params, setParams] = useSearchParams();
  const circuits = useAsync(() => (era ? getCircuits(era) : Promise.resolve(null)), [era]);
  const list = circuits.data || [];
  const selected = list.find((c) => c.id === params.get('circuit')) || list.find((c) => c.id === 'monza') || list[0];
  if (erasError) return <ErrorState error={erasError} onRetry={retryEras} />;
  if (!era) return <LoadingState />;
  return (
    <div className="grid grid-cols-1 lg:grid-cols-[260px_1fr] gap-6 lg:gap-8">
      <AsyncView state={circuits} label="Loading circuits">
        {(cs) => <CircuitPicker circuits={cs} value={selected?.id}
                                onChange={(id) => { const n = new URLSearchParams(params); n.set('circuit', id); setParams(n); }} />}
      </AsyncView>
      <div className="min-w-0">{selected && <Curves era={era} circuit={selected.id} />}</div>
    </div>
  );
}

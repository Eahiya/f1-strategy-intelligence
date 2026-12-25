import React, { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { getCircuits, getDegradation, useAsync } from '../api';
import { useEra } from '../components/AppShell';
import RailLayout from '../components/Rail';
import { TyreGlyph } from '../components/Tyre';
import DegradationChart from '../components/DegradationChart';
import { AsyncView, ErrorState, LoadingState } from '../components/States';
import { COMPOUND_NAMES } from '../theme';

function CompoundFacts({ label, c, era }) {
  const pooled = Math.round((1 - c.weight_local) * 100);
  const { b1, b2, breakpoint, offset } = c.params;
  const cliff = Math.abs(b2) > 1e-6;
  const signed = (v, d) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(d)}`;
  return (
    <div className="panel p-5">
      <div className="flex items-center gap-2">
        <TyreGlyph compound={label} size={24} />
        <h3 className="text-[19px] font-semibold">{COMPOUND_NAMES[label]}</h3>
        {c.grade && <span className="muted num text-[14px]">Pirelli {c.grade}</span>}
      </div>
      <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-2 mt-4 text-[14px]">
        <dt className="muted">Pace when new, vs medium</dt><dd className="num text-right">{signed(offset, 2)} s</dd>
        {cliff ? (
          <>
            <dt className="muted">Wear before the cliff</dt><dd className="num text-right">{signed(b1, 3)} s/lap</dd>
            <dt className="muted">Cliff after</dt><dd className="num text-right">{breakpoint} laps</dd>
            <dt className="muted">Extra wear after it</dt><dd className="num text-right">{signed(b2, 3)} s/lap</dd>
          </>
        ) : (
          <><dt className="muted">Wear</dt><dd className="num text-right">{signed(b1, 3)} s/lap</dd></>
        )}
      </dl>
      {!cliff && (
        <p className="muted text-[13px] mt-3">Steady wear, no cliff: on races the model had not seen, a cliff predicted
          this tyre's wear no better.</p>
      )}
      {b1 < 0 && (
        <p className="muted text-[13px] mt-3">Laps get slightly quicker at first: the tyre is still coming in, which
          the fit reads as negative wear.</p>
      )}
      <p className="muted text-[13px] mt-3 border-t border-[var(--rule)] pt-3">
        {c.n_stints
          ? `${c.n_stints} stints at this circuit; ${pooled}% of the estimate is borrowed from the ${era} average for ${c.pooled_toward}.`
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
        const unseen = labels.filter((l) => d.compounds[l].observed_to == null);
        return (
          <div className="flex flex-col gap-6">
            <header>
              <h1 className="text-[40px] md:text-[56px] font-bold leading-[0.95]">{d.name}</h1>
              <p className="muted mt-3 reading">
                How much slower each lap gets as a tyre ages. Solid lines are the fitted curves, shaded bands the 80%
                range for the next race here (including normal year-to-year change), and dots real clean laps with the
                fuel effect removed. Dashed lines go beyond the oldest tyre run here: the model is extending the curve,
                not measuring it.
              </p>
              {d.management?.sentence && <p className="muted mt-2 reading text-[14px]">{d.management.sentence}</p>}
            </header>
            <div className="flex flex-wrap gap-2" role="group" aria-label="Tyres shown">
              {labels.map((l) => (
                <button key={l} type="button" aria-pressed={shown.includes(l)}
                        className={`btn flex items-center gap-2 ${shown.includes(l) ? 'border-[var(--muted)]' : 'opacity-45'}`}
                        onClick={() => setShown((s) => (s.includes(l) ? s.filter((x) => x !== l) : [...s, l]))}>
                  <TyreGlyph compound={l} size={18} />
                  {COMPOUND_NAMES[l]}
                </button>
              ))}
            </div>
            {unseen.length > 0 && (
              <p className="text-[14px] reading" role="note">
                {unseen.map((l) => COMPOUND_NAMES[l]).join(' and ')} {unseen.length === 1 ? 'was' : 'were'} not
                run here, so {unseen.length === 1 ? 'its curve is' : 'their curves are'} borrowed from the season
                average for {unseen.length === 1 ? 'that' : 'each'} compound and drawn dashed, with no range.
              </p>
            )}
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
  if (circuits.error) return <ErrorState error={circuits.error} onRetry={circuits.retry} />;
  if (!era || (!circuits.data && circuits.loading)) return <LoadingState label="Loading circuits" />;
  const items = list.map((c) => ({ id: c.id, title: c.name,
                                   sub: `${c.country}, ${c.n_races} ${c.n_races === 1 ? 'race' : 'races'} of data` }));
  return (
    <RailLayout label="Circuit" items={items} value={selected?.id}
                onChange={(id) => { const n = new URLSearchParams(params); n.set('circuit', id); setParams(n); }}>
      {selected && <Curves era={era} circuit={selected.id} />}
    </RailLayout>
  );
}

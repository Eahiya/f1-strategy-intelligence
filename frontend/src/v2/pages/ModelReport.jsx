import React from 'react';
import { getReport, useAsync } from '../api';
import { AsyncView } from '../components/States';
import { formatPct } from '../theme';

const STEP_NAMES = {
  lap1: 'Opening lap', pit_in: 'Pit entry laps', pit_out: 'Pit exit laps', null_time: 'No lap time recorded',
  track_status: 'Safety car, VSC or red flag', restart: 'First lap after a restart', wet_compound: 'On intermediate or wet tyres',
  wet_race: 'Rest of a wet race', outlier: 'Traffic or incidents (over 107% of stint median)',
};
const MODEL_NAMES = {
  model: 'Bayesian tyre model (used for strategy)', lgbm: 'LightGBM challenger',
  baseline_linear: 'Single linear wear rate per tyre', baseline_mean: 'No wear (predict no change)',
};
const REPO = 'https://github.com/Eahiya/f1-strategy-intelligence/blob/main/docs/METHODOLOGY.md';

function Tile({ value, label }) {
  return (
    <div>
      <div className="num text-[34px] font-semibold leading-none">{value}</div>
      <div className="muted text-[13px] mt-1">{label}</div>
    </div>
  );
}

function Funnel({ steps, total }) {
  const removed = steps.filter((s) => s.removed > 0);
  const max = Math.max(...removed.map((s) => s.removed), 1);
  return (
    <div className="flex flex-col gap-2">
      {removed.map((s) => (
        <div key={s.step} className="grid grid-cols-[1fr_auto] md:grid-cols-[260px_1fr_80px] items-center gap-3 text-[14px]">
          <span>{STEP_NAMES[s.step] || s.step}</span>
          <div className="hidden md:block h-2 rounded bg-[var(--panel-2)]">
            <div className="h-2 rounded bg-[var(--muted)]" style={{ width: `${(100 * s.removed) / max}%` }} />
          </div>
          <span className="num text-right">−{s.removed.toLocaleString()}</span>
        </div>
      ))}
      <div className="grid grid-cols-[1fr_auto] md:grid-cols-[260px_1fr_80px] gap-3 text-[14px] font-semibold border-t border-[var(--rule)] pt-2">
        <span>Clean laps used for fitting</span><span className="hidden md:block" />
        <span className="num text-right">{steps[steps.length - 1].remaining.toLocaleString()}</span>
      </div>
      <div className="muted text-[12px]">of {total.toLocaleString()} laps downloaded</div>
    </div>
  );
}

function Confusion({ sc }) {
  const max = Math.max(...sc.confusion.flat(), 1);
  return (
    <div>
      <div className="overflow-x-auto"><table className="text-[13px] md:text-[14px] num border-separate border-spacing-1">
        <thead>
          <tr>
            <th />
            {sc.labels.map((l) => <th key={l} className="muted font-normal px-1 md:px-2 whitespace-nowrap"><span className="hidden md:inline">model </span>{l}-stop</th>)}
          </tr>
        </thead>
        <tbody>
          {sc.confusion.map((row, i) => (
            <tr key={i}>
              <th className="muted font-normal text-right pr-2 whitespace-nowrap"><span className="hidden md:inline">teams </span>{sc.labels[i]}-stop</th>
              {row.map((v, j) => (
                <td key={j} className="w-14 md:w-20 h-12 text-center rounded"
                    style={{ background: `rgba(${i === j ? '92,207,138' : '231,233,236'},${0.08 + (0.5 * v) / max})` }}>
                  {v}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table></div>
      <p className="md:hidden muted text-[12px] mt-1">Rows: what most of the top ten did. Columns: the model's plan.</p>
    </div>
  );
}

function DecileChart({ hist, n }) {
  const [hover, setHover] = React.useState(null);
  const uniform = n / 10;
  const max = Math.max(...hist, uniform) * 1.1;
  const H = 140;
  return (
    <div>
      <div className="relative" style={{ height: H }} role="img"
           aria-label={`Actual race times by decile of the simulated range: ${hist.join(', ')}; ${Math.round(uniform)} each if calibrated`}>
        <div className="absolute inset-x-0 border-t border-dashed border-[var(--muted)]"
             style={{ bottom: `${(100 * uniform) / max}%` }} />
        <span className="absolute right-0 muted text-[12px] num -translate-y-full pr-1"
              style={{ bottom: `${(100 * uniform) / max}%` }}>{Math.round(uniform)} if calibrated</span>
        <div className="absolute inset-0 grid grid-cols-10 gap-[2px] items-end">
          {hist.map((v, i) => (
            <div key={i} className="relative h-full flex items-end cursor-default"
                 onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <div className="w-full rounded-t-[4px] bg-[var(--text)]" style={{ height: `${(100 * v) / max}%`, opacity: hover === null || hover === i ? 1 : 0.55 }} />
              {hover === i && (
                <div className="absolute bottom-full left-1/2 -translate-x-1/2 mb-1 panel px-2 py-1 text-[12px] whitespace-nowrap z-10">
                  <span className="num font-semibold">{v}</span> drivers between the {i * 10}th and {(i + 1) * 10}th percentile
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
      <div className="grid grid-cols-10 gap-[2px] mt-1 muted text-[11px] num text-center">
        {hist.map((_, i) => <span key={i}>{i * 10}–{(i + 1) * 10}</span>)}
      </div>
      <p className="muted text-[12px] mt-1">Where each real race time fell among its simulated times (percentile).
        Tall end bars mean the range is too narrow, short ones that it is too wide; a lopsided shape means a bias.</p>
    </div>
  );
}

function AgeTable({ rows }) {
  return (
    <table className="w-full text-[14px]">
      <thead><tr className="muted text-left">
        <th className="font-normal py-1">Laps into the stint</th>
        <th className="font-normal text-right">Bayesian model</th><th className="font-normal text-right">Linear rate</th>
        <th className="font-normal text-right hidden md:table-cell">Actual change</th>
        <th className="font-normal text-right hidden md:table-cell">Model change</th>
        <th className="font-normal text-right hidden md:table-cell">Laps</th></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.bucket} className="border-t border-[var(--rule)]">
            <td className="py-2 num">{r.bucket}</td>
            <td className={`num text-right ${r.model_mae <= r.linear_mae ? 'font-semibold' : ''}`}>{r.model_mae.toFixed(3)} s</td>
            <td className={`num text-right ${r.linear_mae < r.model_mae ? 'font-semibold' : ''}`}>{r.linear_mae.toFixed(3)} s</td>
            <td className="num text-right hidden md:table-cell">{r.actual_mean >= 0 ? '+' : ''}{r.actual_mean.toFixed(2)} s</td>
            <td className="num text-right hidden md:table-cell">{r.model_mean >= 0 ? '+' : ''}{r.model_mean.toFixed(2)} s</td>
            <td className="num text-right hidden md:table-cell">{r.n.toLocaleString()}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function ModelReport() {
  const state = useAsync(() => getReport(), []);
  return (
    <AsyncView state={state} label="Loading report">
      {(r) => {
        const m = r.metrics;
        const ld = m.lap_delta || {};
        const best = Object.entries(ld).sort((a, b) => a[1].mae - b[1].mae)[0]?.[0];
        return (
          <div className="flex flex-col gap-8 max-w-[1100px]">
            <header>
              <h1 className="text-[40px] md:text-[56px] font-bold leading-[0.95]">How well does it work?</h1>
              <p className="muted mt-3 reading">
                Every race is held out in turn: the model is refitted without it, then judged on that race's tyre wear,
                stop count and pit timing. The fuel effect and where each tyre's cliff falls are settled on all races of an
                era, so they are not fully held out.
              </p>
            </header>
            <section className="grid grid-cols-2 md:grid-cols-4 gap-6">
              <Tile value={r.dataset.races} label={`races, ${r.dataset.seasons[0]}–${r.dataset.seasons[r.dataset.seasons.length - 1]}`} />
              <Tile value={r.dataset.clean_laps.toLocaleString()} label="clean laps fitted" />
              <Tile value={r.dataset.circuits} label="circuits" />
              <Tile value={formatPct(m.stop_count.accuracy)} label="stop counts matching the top ten" />
            </section>

            <section className="panel p-5">
              <h2 className="section-title">Tyre wear prediction</h2>
              <p className="muted text-[14px] reading mb-4">Error in predicting how much slower each lap gets within a stint,
                on races the model never saw. Lower is better.</p>
              <table className="w-full text-[14px]">
                <thead><tr className="muted text-left"><th className="font-normal py-1">Model</th>
                  <th className="font-normal hidden md:table-cell w-[34%]" aria-label="Error bar" />
                  <th className="font-normal text-right">Mean abs. error</th><th className="font-normal text-right">RMSE</th>
                  <th className="font-normal text-right hidden md:table-cell">Laps</th></tr></thead>
                <tbody>
                  {['model', 'lgbm', 'baseline_linear', 'baseline_mean'].filter((k) => ld[k]).map((k) => (
                    <tr key={k} className={`border-t border-[var(--rule)] ${k === best ? 'font-semibold' : ''}`}>
                      <td className="py-2 pr-3">{MODEL_NAMES[k]}</td>
                      <td className="hidden md:table-cell pr-4">
                        <div className="h-[6px] rounded bg-[var(--panel-2)]">
                          <div className={`h-[6px] rounded ${k === 'model' ? 'bg-[var(--text)]' : 'bg-[var(--rule-strong)]'}`}
                               style={{ width: `${(100 * ld[k].mae) / Math.max(...Object.values(ld).map((v) => v.mae))}%` }} />
                        </div>
                      </td>
                      <td className="num text-right whitespace-nowrap">{ld[k].mae.toFixed(3)} s</td>
                      <td className="num text-right whitespace-nowrap pl-2">{ld[k].rmse.toFixed(3)} s</td>
                      <td className="num text-right hidden md:table-cell">{ld[k].n.toLocaleString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>

            {(m.lap_delta_by_age || []).length > 0 && (
              <section className="panel p-5">
                <h2 className="section-title">Wear error by stint age</h2>
                <p className="muted text-[14px] reading mb-4">The same error, split by how far into the stint the lap was.
                  Average change is relative to the stint's first clean lap.</p>
                <AgeTable rows={m.lap_delta_by_age} />
              </section>
            )}

            {m.calibration.pit_hist && (
              <section className="panel p-5">
                <h2 className="section-title">Calibration by decile</h2>
                <DecileChart hist={m.calibration.pit_hist} n={m.calibration.n} />
              </section>
            )}

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <section className="panel p-5">
                <h2 className="section-title">Stop count</h2>
                <p className="muted text-[14px] mb-4">Model recommendation against what most of the top ten did.</p>
                <Confusion sc={m.stop_count} />
              </section>
              <section className="panel p-5 flex flex-col gap-5">
                <div>
                  <h2 className="section-title">Pit timing</h2>
                  <p className="mt-1">The recommended first stop was on average{' '}
                    <span className="num font-semibold">{m.pit_window.mae_laps ?? '–'} laps</span> from the top ten's median
                    first stop (median gap {m.pit_window.median_laps ?? '–'} laps).</p>
                </div>
                <div>
                  <h2 className="section-title">Calibration</h2>
                  <p className="mt-1"><span className="num font-semibold">{formatPct(m.calibration.inside_p10_p90)}</span> of
                    actual race times fell inside the simulated 80% range for the strategy that driver ran (ideal: 80%,
                    {' '}{m.calibration.n} drivers).</p>
                </div>
                <div>
                  <h2 className="section-title">Fuel</h2>
                  <p className="mt-1">Each lap of fuel costs{' '}
                    {Object.entries(r.fuel_s_per_lap).map(([era, v], i) => (
                      <span key={era}>{i ? ', and ' : ''}<span className="num font-semibold">{v.toFixed(3)} s</span> ({era} cars)</span>
                    ))}, estimated from drivers who stopped on different laps.</p>
                </div>
              </section>
            </div>

            <section className="panel p-5">
              <h2 className="section-title mb-3">From raw laps to clean laps</h2>
              <Funnel steps={r.funnel} total={r.dataset.laps} />
            </section>

            <section>
              <h2 className="section-title mb-2">Known limitations</h2>
              <ul className="list-disc pl-5 flex flex-col gap-2 reading">
                {r.limitations.map((l) => <li key={l}>{l}</li>)}
              </ul>
              <p className="muted text-[14px] mt-4">Method, formulas and cleaning rules are written up in the{' '}
                <a className="underline" href={REPO}>methodology notes</a>.</p>
            </section>
          </div>
        );
      }}
    </AsyncView>
  );
}

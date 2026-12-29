import React, { useMemo } from 'react';
import { Bar, BarChart, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { comparePlans, useAsync } from '../api';
import { describeMargin, describeSplit, planOption } from '../compare';
import { encodePlan } from '../scenario';
import { SERIES, TOOLTIP, formatPct, planName } from '../theme';
import { ErrorState, LoadingState } from './States';
import About from './About';

const plain = ({ compounds, pit_laps }) => ({ compounds, pit_laps });

function PlanSelect({ id, label, value, options, onChange }) {
  return (
    <label className="flex flex-col gap-1 min-w-0 flex-1">
      <span className="muted text-[13px]" id={id}>{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)} aria-labelledby={id} className="w-full">
        {options.map((o) => <option key={o.code} value={o.code}>{o.text}</option>)}
      </select>
    </label>
  );
}

/** Any two plans on the same 2,000 simulated races: who finishes ahead, how often, and by how much. */
export default function HeadToHead({ era, circuit, ranked, own, overrides, pair, onPair }) {
  const options = useMemo(() => {
    const seen = new Map();
    const add = (plan, prefix = '') => {
      const o = planOption(plan);
      if (!seen.has(o.code)) seen.set(o.code, { ...o, text: prefix + o.text, plan: plain(plan) });
    };
    if (own) add(own, 'Your plan: ');
    ranked.forEach((r, i) => add(r, i === 0 ? 'Recommended: ' : ''));
    (pair || []).forEach((p) => add(p));
    return [...seen.values()];
  }, [ranked, own, pair]);
  const [a, b] = pair || [plain(ranked[0]), plain(ranked[1])];
  const key = `${encodePlan(a)}~${encodePlan(b)}`;
  const state = useAsync(() => comparePlans({ era, circuit, plans: [a, b], ...overrides }),
                         [era, circuit, key, overrides]);
  const pick = (side, code) => {
    const plan = options.find((o) => o.code === code).plan;
    const other = side === 0 ? b : a;
    if (encodePlan(plan) === encodePlan(other)) onPair(side === 0 ? [plan, a] : [b, plan]);   // picking the other side swaps
    else onPair(side === 0 ? [plan, b] : [a, plan]);
  };
  const d = state.data;
  const nameA = d ? planName(d.plans[0]) : '';
  const nameB = d ? planName(d.plans[1]) : '';
  const bars = d ? d.histogram.counts.map((c, i) => {
    const mid = (d.histogram.edges[i] + d.histogram.edges[i + 1]) / 2;
    // The end bins also hold every race beyond them (the histogram spans the 1st to 99th percentile).
    const tail = i === 0 || i === d.histogram.counts.length - 1;
    return { x: mid, pct: (100 * c) / d.n_races, tail };
  }) : [];
  const ticks = (() => {
    if (!bars.length) return [];
    const lo = bars[0].x;
    const hi = bars[bars.length - 1].x;
    const step = hi - lo > 80 ? 20 : hi - lo > 30 ? 10 : 5;
    const out = [];
    for (let t = Math.ceil(lo / step) * step; t <= hi; t += step) out.push(t);
    return out;
  })();

  return (
    <section className="panel p-5 md:p-6" aria-labelledby="h2h-title">
      <h2 id="h2h-title" className="section-title">Head-to-head</h2>
      <p className="muted text-[14px] reading mt-1">Pick any two plans and see how often each one wins.</p>
      <About>Both plans run through the same 2,000 simulated races, so every race is a straight fight between them.</About>
      <div className="flex flex-col md:flex-row gap-3 md:items-end mt-4">
        <PlanSelect id="h2h-a" label="Plan A" value={encodePlan(a)} options={options} onChange={(c) => pick(0, c)} />
        <button type="button" className="btn self-start md:self-end" onClick={() => onPair([b, a])}>Swap</button>
        <PlanSelect id="h2h-b" label="Plan B" value={encodePlan(b)} options={options} onChange={(c) => pick(1, c)} />
      </div>
      {state.error && <div className="mt-4"><ErrorState error={state.error} onRetry={state.retry} /></div>}
      {!d && state.loading && <LoadingState label="Racing the two plans" />}
      {d && (
        <div className={`mt-5 ${state.loading ? 'opacity-60' : ''}`} aria-busy={state.loading} data-testid="h2h-result">
          <p className="text-[18px] md:text-[20px] font-semibold reading">
            Plan A ({nameA}) finishes ahead in {formatPct(d.a_ahead)} of {d.n_races.toLocaleString('en-GB')} races.
          </p>
          <p className="reading mt-2">In a typical race it is {describeMargin(d.margin.median)}. In 8 races out of 10
            the result falls between {describeMargin(d.margin.p10)} and {describeMargin(d.margin.p90)}.</p>
          <p className="reading mt-2">{describeSplit(d)}</p>
          <div className="mt-4" role="img"
               aria-label={`Race-by-race margin of plan A over plan B: typically ${describeMargin(d.margin.median)}`}>
            <ResponsiveContainer width="100%" height={200}>
              <BarChart data={bars} margin={{ top: 8, right: 12, bottom: 22, left: 0 }} barCategoryGap={1}>
                <XAxis dataKey="x" type="number" domain={['dataMin', 'dataMax']} stroke="#3a434c" ticks={ticks}
                       tickFormatter={(v) => `${v > 0 ? '+' : ''}${v.toFixed(0)}`}
                       label={{ value: `← plan B (${nameB}) faster · plan A faster →  (s)`, position: 'insideBottom', offset: -12 }} />
                <YAxis tickFormatter={(v) => `${v.toFixed(0)}%`} width={40} stroke="#3a434c" />
                <ReferenceLine x={0} stroke="#6b7680" />
                <Tooltip contentStyle={TOOLTIP} cursor={{ fill: '#252c33' }}
                         labelFormatter={(v, p) => `Plan A ${describeMargin(Number(v))}${p?.[0]?.payload.tail ? ' or more' : ''}`}
                         formatter={(v) => [`${v.toFixed(1)}% of races`, '']} />
                <Bar dataKey="pct" isAnimationActive={false}>
                  {bars.map((r) => <Cell key={r.x} fill={r.x >= 0 ? SERIES[0] : SERIES[1]} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}
    </section>
  );
}

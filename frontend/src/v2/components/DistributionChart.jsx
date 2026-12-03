import React from 'react';
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import ChartLegend from './ChartLegend';
import { SERIES, TOOLTIP, planName } from '../theme';

/** Overlaid race-time distributions (histograms share edges) relative to the best plan's mean. */
export default function DistributionChart({ ranked, n }) {
  const top = ranked.slice(0, 3).filter((r) => r.histogram);
  if (!top.length) return null;
  const best = top[0].mean;
  const edges = top[0].histogram.edges;
  const data = edges.slice(0, -1).map((e, i) => {
    const row = { x: ((e + edges[i + 1]) / 2 - best) };
    top.forEach((r, k) => {
      row[`s${k}`] = (100 * r.histogram.counts[i]) / n;
    });
    return row;
  });
  // Trim empty tails (a rare long safety-car race would otherwise squash the body of the distribution).
  const has = data.map((row) => top.some((_, k) => row[`s${k}`] >= 0.25));
  const first = Math.max(0, has.indexOf(true) - 1);
  const last = Math.min(data.length - 1, has.lastIndexOf(true) + 1);
  const shown = data.slice(first, last + 1);
  return (
    <>
    <ChartLegend items={top.map((r, k) => ({ color: SERIES[k], plan: r }))} />
    <ResponsiveContainer width="100%" height={230}>
      <AreaChart data={shown} margin={{ top: 8, right: 12, bottom: 22, left: 0 }}>
        <CartesianGrid stroke="#252c33" vertical={false} />
        <XAxis
          dataKey="x"
          type="number"
          domain={['dataMin', 'dataMax']}
          tickFormatter={(v) => `${v > 0 ? '+' : ''}${v.toFixed(0)}`}
          label={{ value: 'Race time vs best plan average (s)', position: 'insideBottom', offset: -12 }}
          stroke="#3a434c"
        />
        <YAxis tickFormatter={(v) => `${v.toFixed(0)}%`} width={40} stroke="#3a434c" />
        <Tooltip
          contentStyle={TOOLTIP}
          labelFormatter={(v) => `${v > 0 ? '+' : ''}${Number(v).toFixed(1)} s`}
          formatter={(v, k) => [`${v.toFixed(1)}% of races`, planName(top[Number(k.slice(1))])]}
        />
        {top.map((_, k) => (
          <Area key={k} type="monotone" dataKey={`s${k}`} stroke={SERIES[k]} fill={SERIES[k]} fillOpacity={k ? 0.08 : 0.18}
                strokeWidth={k ? 1.5 : 2} isAnimationActive={false} />
        ))}
      </AreaChart>
    </ResponsiveContainer>
    </>
  );
}

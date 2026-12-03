import React from 'react';
import { Area, AreaChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { SERIES, planName } from '../theme';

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
  return (
    <ResponsiveContainer width="100%" height={240}>
      <AreaChart data={data} margin={{ top: 8, right: 12, bottom: 22, left: 0 }}>
        <CartesianGrid stroke="#2b3036" vertical={false} />
        <XAxis
          dataKey="x"
          type="number"
          domain={['dataMin', 'dataMax']}
          tickFormatter={(v) => `${v > 0 ? '+' : ''}${v.toFixed(0)}`}
          label={{ value: 'Race time vs best plan average (s)', position: 'insideBottom', offset: -12 }}
          stroke="#2b3036"
        />
        <YAxis tickFormatter={(v) => `${v.toFixed(0)}%`} width={40} stroke="#2b3036" />
        <Tooltip
          contentStyle={{ background: '#20242a', border: '1px solid #2b3036', borderRadius: 6 }}
          labelFormatter={(v) => `${v > 0 ? '+' : ''}${Number(v).toFixed(1)} s`}
          formatter={(v, k) => [`${v.toFixed(1)}% of races`, planName(top[Number(k.slice(1))])]}
        />
        <Legend
          verticalAlign="top"
          height={28}
          formatter={(k) => <span className="text-[13px] text-[var(--text)]">{planName(top[Number(k.slice(1))])}</span>}
        />
        {top.map((_, k) => (
          <Area key={k} type="monotone" dataKey={`s${k}`} stroke={SERIES[k]} fill={SERIES[k]} fillOpacity={k ? 0.08 : 0.18}
                strokeWidth={k ? 1.5 : 2} isAnimationActive={false} />
        ))}
      </AreaChart>
    </ResponsiveContainer>
  );
}

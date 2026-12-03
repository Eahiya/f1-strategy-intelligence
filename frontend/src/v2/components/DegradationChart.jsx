import React from 'react';
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from 'recharts';
import { COMPOUND_COLORS, COMPOUND_NAMES } from '../theme';

/** Fitted lap-time curves (fuel-corrected, relative to a new reference tyre) with 80% bands and real laps. */
export default function DegradationChart({ compounds, shown }) {
  const labels = shown.filter((l) => compounds[l]);
  const maxAge = Math.max(...labels.map((l) => compounds[l].curve.length - 1), 1);
  const rows = Array.from({ length: maxAge + 1 }, (_, age) => {
    const row = { age };
    labels.forEach((l) => {
      const pt = compounds[l].curve[age];
      if (pt) {
        row[`${l}_mean`] = pt.mean;
        row[`${l}_band`] = [pt.p10, pt.p90];
      }
    });
    return row;
  });
  const ys = labels.flatMap((l) => [...compounds[l].curve.map((c) => c.mean), ...compounds[l].points.map((p) => p.delta)]);
  const lo = Math.floor(Math.min(...ys) - 0.3);
  const hi = Math.ceil(Math.max(...ys) + 0.3);
  return (
    <ResponsiveContainer width="100%" height={380}>
      <ComposedChart data={rows} margin={{ top: 10, right: 16, bottom: 24, left: 4 }}>
        <CartesianGrid stroke="#2b3036" vertical={false} />
        <XAxis dataKey="age" type="number" domain={[0, maxAge]} stroke="#2b3036"
               label={{ value: 'Tyre age (laps)', position: 'insideBottom', offset: -14 }} />
        <YAxis domain={[lo, hi]} stroke="#2b3036" width={48} tickFormatter={(v) => `${v > 0 ? '+' : ''}${v}`}
               label={{ value: 'Lap time vs new reference tyre (s)', angle: -90, position: 'insideLeft', offset: 10, style: { textAnchor: 'middle' } }} />
        <Tooltip contentStyle={{ background: '#20242a', border: '1px solid #2b3036', borderRadius: 6 }}
                 labelFormatter={(a) => `Tyre age ${a} laps`}
                 formatter={(v, k) => {
                   const l = String(k).split('_')[0];
                   if (Array.isArray(v)) return [`${v[0].toFixed(2)} to ${v[1].toFixed(2)} s`, `${COMPOUND_NAMES[l]} 80% band`];
                   return [`${Number(v).toFixed(2)} s`, `${COMPOUND_NAMES[l] || 'Lap'} fitted`];
                 }} />
        {labels.map((l) => (
          <Area key={`${l}_band`} dataKey={`${l}_band`} stroke="none" fill={COMPOUND_COLORS[l]} fillOpacity={0.16}
                isAnimationActive={false} />
        ))}
        {labels.map((l) => (
          <Scatter key={`${l}_pts`} data={compounds[l].points.map((p) => ({ age: p.age, [`${l}_pt`]: p.delta }))}
                   dataKey={`${l}_pt`} fill={COMPOUND_COLORS[l]} fillOpacity={0.28} shape="circle" r={2} isAnimationActive={false} />
        ))}
        {labels.map((l) => (
          <Line key={`${l}_mean`} dataKey={`${l}_mean`} stroke={COMPOUND_COLORS[l]} strokeWidth={2.5} dot={false}
                isAnimationActive={false} />
        ))}
        {labels.map((l) => (
          <ReferenceLine key={`${l}_bp`} x={compounds[l].params.breakpoint} stroke={COMPOUND_COLORS[l]} strokeDasharray="4 4"
                         strokeOpacity={0.6} label={{ value: 'cliff', fill: '#8e959e', fontSize: 11, position: 'top' }} />
        ))}
      </ComposedChart>
    </ResponsiveContainer>
  );
}

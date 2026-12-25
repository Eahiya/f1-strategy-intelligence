import React from 'react';
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from 'recharts';
import { COMPOUND_COLORS, COMPOUND_NAMES, TOOLTIP } from '../theme';

/** Fitted lap-time curves (fuel-corrected, relative to a new reference tyre) with 80% bands and real laps. */
export default function DegradationChart({ compounds, shown }) {
  const labels = shown.filter((l) => compounds[l]);
  const maxAge = Math.max(...labels.map((l) => compounds[l].curve.length - 1), 1);
  const rows = Array.from({ length: maxAge + 1 }, (_, age) => {
    const row = { age };
    labels.forEach((l) => {
      const pt = compounds[l].curve[age];
      const seen = compounds[l].observed_to;
      if (pt) {
        // Solid up to the oldest tyre seen here, dashed beyond; both hold the joining lap so the line is unbroken.
        if (seen != null && age <= seen) row[`${l}_mean`] = pt.mean;
        if (seen == null || age >= seen) row[`${l}_beyond`] = pt.mean;
        if (pt.p90 > pt.p10) row[`${l}_band`] = [pt.p10, pt.p90];
      }
    });
    return row;
  });
  // Scale the y-axis to the curves and bands, not to the few extreme laps (those are clipped at the edge).
  const ys = labels.flatMap((l) => compounds[l].curve.flatMap((c) => [c.p10, c.p90]));
  const pts = labels.flatMap((l) => compounds[l].points.map((p) => p.delta)).sort((a, b) => a - b);
  const q = (f) => (pts.length ? pts[Math.floor(f * (pts.length - 1))] : 0);
  const lo = Math.floor(Math.min(...ys, q(0.02)) - 0.2);
  const hi = Math.ceil(Math.max(...ys, q(0.98)) + 0.2);
  const clip = (v) => Math.max(lo, Math.min(hi, v));
  return (
    <ResponsiveContainer width="100%" height={400}>
      <ComposedChart data={rows} margin={{ top: 24, right: 16, bottom: 24, left: 4 }}>
        <CartesianGrid stroke="#252c33" vertical={false} />
        <XAxis dataKey="age" type="number" domain={[0, maxAge]} stroke="#3a434c" allowDecimals={false}
               label={{ value: 'Tyre age (laps)', position: 'insideBottom', offset: -14 }} />
        <YAxis domain={[lo, hi]} stroke="#3a434c" width={52} allowDataOverflow
               tickFormatter={(v) => `${v > 0 ? '+' : ''}${v} s`}
               label={{ value: 'Slower than a new tyre', angle: -90, position: 'insideLeft', offset: 4, style: { textAnchor: 'middle' } }} />
        <Tooltip contentStyle={TOOLTIP}
                 labelFormatter={(a) => `Tyre age ${a} laps`}
                 formatter={(v, k) => {
                   const l = String(k).split('_')[0];
                   if (Array.isArray(v)) return [`${v[0].toFixed(2)} to ${v[1].toFixed(2)} s`, `${COMPOUND_NAMES[l]} 80% band`];
                   const what = String(k).endsWith('_beyond') ? 'extrapolated' : 'fitted';
                   return [`${Number(v).toFixed(2)} s`, `${COMPOUND_NAMES[l] || 'Lap'} ${what}`];
                 }} />
        {labels.map((l) => (
          <Area key={`${l}_band`} dataKey={`${l}_band`} stroke="none" fill={COMPOUND_COLORS[l]} fillOpacity={0.12}
                isAnimationActive={false} />
        ))}
        {labels.map((l) => (
          <Scatter key={`${l}_pts`} data={compounds[l].points.map((p) => ({ age: p.age, [`${l}_pt`]: clip(p.delta) }))}
                   dataKey={`${l}_pt`} isAnimationActive={false}
                   shape={({ cx, cy }) => <circle cx={cx} cy={cy} r={1.8} fill={COMPOUND_COLORS[l]} fillOpacity={0.3} />} />
        ))}
        {labels.map((l) => (
          <Line key={`${l}_mean`} dataKey={`${l}_mean`} stroke={COMPOUND_COLORS[l]} strokeWidth={2.5} dot={false}
                isAnimationActive={false} />
        ))}
        {labels.map((l) => (
          <Line key={`${l}_beyond`} dataKey={`${l}_beyond`} stroke={COMPOUND_COLORS[l]} strokeWidth={2} dot={false}
                strokeDasharray="6 5" strokeOpacity={0.8} isAnimationActive={false} />
        ))}
        {labels.filter((l) => Math.abs(compounds[l].params.b2) > 1e-6).map((l, i) => (
          <ReferenceLine key={`${l}_bp`} x={compounds[l].params.breakpoint} stroke={COMPOUND_COLORS[l]} strokeDasharray="4 4"
                         strokeOpacity={0.55}
                         label={{ value: `${COMPOUND_NAMES[l]} cliff`, fill: COMPOUND_COLORS[l], fontSize: 11,
                                  position: 'insideTopLeft', dy: 2 + 14 * i, dx: 2 }} />
        ))}
      </ComposedChart>
    </ResponsiveContainer>
  );
}

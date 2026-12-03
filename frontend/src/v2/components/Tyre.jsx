import React from 'react';
import { COMPOUND_COLORS, COMPOUND_NAMES } from '../theme';

/** A tyre drawn as its sidewall: a ring in the compound colour around the compound's initial. */
export function TyreGlyph({ compound, size = 18, title }) {
  const color = COMPOUND_COLORS[compound] || '#6b737c';
  const name = COMPOUND_NAMES[compound] || compound;
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" role="img" aria-label={title || name} className="shrink-0">
      <circle cx="10" cy="10" r="8.2" fill="#0e1114" stroke={color} strokeWidth="3.2" />
      <text x="10" y="10.5" textAnchor="middle" dominantBaseline="middle" fontSize="8.5" fontWeight="700"
            fill={color} fontFamily="Barlow Semi Condensed, sans-serif">
        {name.charAt(0)}
      </text>
    </svg>
  );
}

/** A plan's tyre sequence as glyphs, e.g. (S)(M). */
export function TyreSequence({ compounds, size = 18 }) {
  return (
    <span className="inline-flex items-center gap-[3px] align-middle"
          aria-label={compounds.map((c) => COMPOUND_NAMES[c] || c).join(' then ')}>
      {compounds.map((c, i) => <TyreGlyph key={i} compound={c} size={size} />)}
    </span>
  );
}

/** "1-stop" followed by the tyre sequence. */
export function PlanLabel({ plan, size = 18, className = '' }) {
  return (
    <span className={`inline-flex items-center gap-2 ${className}`}>
      <span className="num font-semibold">{plan.stops}-stop</span>
      <TyreSequence compounds={plan.compounds} size={size} />
    </span>
  );
}

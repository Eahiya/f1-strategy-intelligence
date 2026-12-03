import React from 'react';
import { PlanLabel } from './Tyre';

/** Legend drawn above a chart in HTML, so it never covers the data. items: [{color, plan?, label?, dashed?}] */
export default function ChartLegend({ items }) {
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1 mb-3 text-[13px]">
      {items.map((it, i) => (
        <li key={i} className="flex items-center gap-2">
          <span className="inline-block w-5 h-0 border-t-2" style={{ borderColor: it.color, borderStyle: it.dashed ? 'dashed' : 'solid' }} />
          {it.plan ? <PlanLabel plan={it.plan} size={15} /> : <span>{it.label}</span>}
        </li>
      ))}
    </ul>
  );
}

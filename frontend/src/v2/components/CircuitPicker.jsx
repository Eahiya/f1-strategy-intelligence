import React, { useMemo, useState } from 'react';

export default function CircuitPicker({ circuits, value, onChange }) {
  const [q, setQ] = useState('');
  const list = useMemo(
    () => circuits.filter((c) => `${c.name} ${c.country}`.toLowerCase().includes(q.toLowerCase())),
    [circuits, q],
  );
  return (
    <div className="flex flex-col gap-2">
      <input
        className="field"
        placeholder="Find a circuit"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        aria-label="Find a circuit"
      />
      <ul className="max-h-[60vh] overflow-y-auto flex flex-col" role="listbox" aria-label="Circuits">
        {list.map((c) => (
          <li key={c.id}>
            <button
              type="button"
              role="option"
              aria-selected={c.id === value}
              onClick={() => onChange(c.id)}
              className={`w-full text-left px-3 py-2 rounded-md border-l-2 ${
                c.id === value ? 'border-[var(--red)] bg-[var(--panel-2)]' : 'border-transparent hover:bg-[var(--panel-2)]'
              }`}
            >
              <div className="font-medium leading-tight">{c.name}</div>
              <div className="muted text-[12px]">
                {c.country}, {c.n_races} {c.n_races === 1 ? 'race' : 'races'} of data
              </div>
            </button>
          </li>
        ))}
        {!list.length && <li className="muted px-3 py-2">No circuit matches “{q}”.</li>}
      </ul>
    </div>
  );
}

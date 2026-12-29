import React, { useEffect, useMemo, useRef, useState } from 'react';

/** Page layout with a picker: a sticky, searchable list beside the content on wide screens, and a compact
 *  dropdown above it on narrow ones so the content isn't pushed below a long list.
 *  items: [{id, title, sub?, badge?, group?, disabled?, disabledNote?}] */
export default function RailLayout({ label, items, value, onChange, searchable = true, children }) {
  const [q, setQ] = useState('');
  const shown = useMemo(
    () => items.filter((i) => `${i.title} ${i.sub || ''}`.toLowerCase().includes(q.toLowerCase())),
    [items, q],
  );
  const groups = [...new Set(shown.map((i) => i.group ?? ''))];
  // Keep the chosen item in view in the list, e.g. a 2023 race opened from a link, without scrolling the page.
  const list = useRef(null);
  useEffect(() => {
    const box = list.current;
    const el = box?.querySelector('[aria-selected="true"]');
    if (!box || !el) return;
    const top = el.offsetTop - box.offsetTop;
    if (top < box.scrollTop || top + el.offsetHeight > box.scrollTop + box.clientHeight) {
      box.scrollTop = Math.max(0, top - box.clientHeight / 3);
    }
  }, [value, items.length]);
  return (
    <div className="grid grid-cols-1 lg:grid-cols-[264px_minmax(0,1fr)] gap-5 lg:gap-10">
      <label className="lg:hidden flex flex-col gap-1 text-[13px] muted">
        {label}
        <select value={value || ''} onChange={(e) => onChange(e.target.value)} className="text-[15px]">
          {groups.map((g) => {
            const opts = items.filter((i) => (i.group ?? '') === g).map((i) => (
              <option key={i.id} value={i.id} disabled={i.disabled}>
                {i.title}{i.disabled && i.disabledNote ? ` (${i.disabledNote})` : ''}
              </option>
            ));
            return g ? <optgroup key={g} label={g}>{opts}</optgroup> : opts;
          })}
        </select>
      </label>

      <aside className="hidden lg:flex flex-col gap-2 sticky top-[84px] self-start max-h-[calc(100vh-108px)]">
        {searchable && (
          <input className="field" placeholder={`Find a ${label.toLowerCase()}`} value={q}
                 onChange={(e) => setQ(e.target.value)} aria-label={`Find a ${label.toLowerCase()}`} />
        )}
        <div ref={list} className="rail relative overflow-y-auto pr-1 -mr-1 flex flex-col gap-3" role="listbox" aria-label={label}>
          {groups.map((g) => (
            <div key={g || 'all'}>
              {g && <div className="muted text-[12px] font-semibold px-3 pt-1 pb-1 num">{g}</div>}
              {shown.filter((i) => (i.group ?? '') === g).map((i) => (
                <button key={i.id} type="button" role="option" aria-selected={i.id === value} disabled={i.disabled}
                        title={i.disabled ? i.disabledNote : undefined} onClick={() => onChange(i.id)}
                        className={`w-full text-left px-3 py-[7px] rounded-md border-l-2 flex items-start justify-between gap-2 ${
                          i.id === value ? 'border-[var(--red)] bg-[var(--panel-2)]'
                            : 'border-transparent hover:bg-[var(--panel)]'} ${i.disabled ? 'opacity-40 cursor-not-allowed' : ''}`}>
                  <span className="min-w-0">
                    <span className="block leading-tight">{i.title}</span>
                    {i.sub && <span className="block muted text-[12px] leading-tight mt-[2px]">{i.sub}</span>}
                  </span>
                  {(i.badge || (i.disabled && i.disabledNote)) && (
                    <span className="text-[11px] muted shrink-0 mt-[2px]">{i.disabled ? i.disabledNote : i.badge}</span>
                  )}
                </button>
              ))}
            </div>
          ))}
          {!shown.length && <p className="muted px-3 py-2">Nothing matches “{q}”.</p>}
        </div>
      </aside>

      <div className="min-w-0">{children}</div>
    </div>
  );
}

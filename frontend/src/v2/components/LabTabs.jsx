import React, { useRef, useState } from 'react';
import { TABS } from '../tabs';

/** The Strategy Lab's tab bar and panels. A panel is mounted the first time it is opened and then kept (hidden)
 *  so results and settings survive switching tabs. */
export default function LabTabs({ tab, onTab, panels }) {
  const [opened, setOpened] = useState(() => new Set([tab]));
  if (!opened.has(tab)) setOpened(new Set([...opened, tab]));
  const refs = useRef({});
  const go = (id) => { onTab(id); refs.current[id]?.focus(); };
  const onKey = (e) => {
    const i = TABS.findIndex((t) => t.id === tab);
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (step) { e.preventDefault(); go(TABS[(i + step + TABS.length) % TABS.length].id); }
    if (e.key === 'Home') { e.preventDefault(); go(TABS[0].id); }
    if (e.key === 'End') { e.preventDefault(); go(TABS[TABS.length - 1].id); }
  };
  return (
    <>
      <div className="md:sticky md:top-[59px] z-10 bg-[var(--bg)] -mx-4 px-4 md:mx-0 md:px-0 border-b border-[var(--rule)]">
        <div role="tablist" aria-label="Strategy Lab" className="flex overflow-x-auto" onKeyDown={onKey}>
          {TABS.map((t) => (
            <button key={t.id} type="button" role="tab" id={`tab-${t.id}`} aria-controls={`panel-${t.id}`}
                    aria-selected={tab === t.id} tabIndex={tab === t.id ? 0 : -1}
                    ref={(el) => { refs.current[t.id] = el; }} onClick={() => onTab(t.id)}
                    className={`px-4 py-3 text-[15px] font-semibold whitespace-nowrap border-b-2 -mb-px ${
                      tab === t.id ? 'border-[var(--red)] text-[var(--text)]'
                        : 'border-transparent text-[var(--muted)] hover:text-[var(--text)]'}`}>
              {t.label}
            </button>
          ))}
        </div>
      </div>
      {TABS.map((t) => (
        <div key={t.id} role="tabpanel" id={`panel-${t.id}`} aria-labelledby={`tab-${t.id}`} hidden={tab !== t.id}
             className={tab === t.id ? 'flex flex-col gap-8' : 'hidden'}>
          {opened.has(t.id) && panels[t.id]}
        </div>
      ))}
    </>
  );
}

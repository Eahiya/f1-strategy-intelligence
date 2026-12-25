import React from 'react';
import { NavLink, useSearchParams } from 'react-router-dom';
import { clearScenario } from '../scenario';
import { getEras, useAsync } from '../api';

const NAV = [
  { to: '/lab', label: 'Strategy Lab', short: 'Strategy' },
  { to: '/tires', label: 'Tyre Model', short: 'Tyres' },
  { to: '/replay', label: 'Race Replay', short: 'Replay' },
  { to: '/pace', label: 'Team Pace', short: 'Pace' },
  { to: '/report', label: 'Model Report', short: 'Report' },
];

const ERA_LABEL = { '2026': '2026 cars', '2023-2025': '2023–25 cars' };

export function useEra() {
  const [params, setParams] = useSearchParams();
  const eras = useAsync(() => getEras(), []);
  const era = params.get('era') || eras.data?.default || null;
  const setEra = (e) => {
    const next = clearScenario(params);   // a what-if or plan for one era need not fit the other
    next.set('era', e);
    setParams(next);
  };
  return { era, eras: eras.data?.eras || [], setEra, erasError: eras.error, retryEras: eras.retry };
}

function EraSwitch({ era, eras, setEra }) {
  if (!eras.length) return null;
  return (
    <div className="flex items-center gap-2">
      <span className="muted text-[13px] hidden sm:inline" id="era-label">Regulations</span>
      <div role="radiogroup" aria-labelledby="era-label" aria-label="Regulation era"
           className="flex rounded-md border border-[var(--rule-strong)] overflow-hidden">
        {[...eras].sort().map((e) => (
          <button key={e} type="button" role="radio" aria-checked={e === era} onClick={() => setEra(e)}
                  className={`px-3 py-1.5 text-[13px] num font-semibold whitespace-nowrap ${
                    e === era ? 'bg-[var(--text)] text-[#0e1114]' : 'text-[var(--muted)] hover:text-[var(--text)]'}`}>
            {ERA_LABEL[e] || e}
          </button>
        ))}
      </div>
    </div>
  );
}

export default function AppShell({ children }) {
  const { era, eras, setEra } = useEra();
  const [params] = useSearchParams();
  const search = params.get('era') ? `?era=${params.get('era')}` : '';
  return (
    <div className="v2">
      <header className="sticky top-0 z-20 bg-[var(--bg)] border-b border-[var(--rule)]">
        <div className="max-w-[1480px] mx-auto px-4 md:px-8 flex flex-wrap items-center gap-x-8 gap-y-2 pt-3 md:pt-0">
          <a href="/lab" className="display text-[22px] font-bold leading-none no-underline md:py-4">
            Pit<span className="text-[var(--red)]">wall</span>
          </a>
          <div className="ml-auto md:order-last"><EraSwitch era={era} eras={eras} setEra={setEra} /></div>
          <nav className="flex w-full md:w-auto -mx-1" aria-label="Main">
            {NAV.map((n) => (
              <NavLink key={n.to} to={`${n.to}${search}`}
                       className={({ isActive }) =>
                         `px-3 py-3 md:py-[18px] text-[15px] font-medium border-b-2 -mb-px whitespace-nowrap ${
                           isActive ? 'border-[var(--red)] text-[var(--text)]'
                             : 'border-transparent text-[var(--muted)] hover:text-[var(--text)]'}`}>
                <span className="hidden sm:inline">{n.label}</span>
                <span className="sm:hidden">{n.short}</span>
              </NavLink>
            ))}
          </nav>
        </div>
      </header>
      <main className="max-w-[1480px] mx-auto px-4 md:px-8 py-6 md:py-8">
        {children}
        <footer className="muted text-[12px] mt-16 pt-4 border-t border-[var(--rule)] flex flex-wrap gap-x-6 gap-y-1">
          <span>Lap data from OpenF1, results from Jolpica (Ergast), tyre allocations from race reports on Wikipedia.</span>
          <span>Unofficial project, not associated with Formula 1.</span>
        </footer>
      </main>
    </div>
  );
}

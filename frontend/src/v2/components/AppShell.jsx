import React from 'react';
import { NavLink, useSearchParams } from 'react-router-dom';
import { getEras, useAsync } from '../api';

const NAV = [
  { to: '/lab', label: 'Strategy Lab', hint: 'Best plan for a circuit' },
  { to: '/tires', label: 'Tyre Model', hint: 'Degradation fitted to real laps' },
  { to: '/replay', label: 'Race Replay', hint: 'Model vs what teams did' },
  { to: '/report', label: 'Model Report', hint: 'Data, metrics, limits' },
];

export function useEra() {
  const [params, setParams] = useSearchParams();
  const eras = useAsync(() => getEras(), []);
  const era = params.get('era') || eras.data?.default || null;
  const setEra = (e) => {
    const next = new URLSearchParams(params);
    next.set('era', e);
    setParams(next);
  };
  return { era, eras: eras.data?.eras || [], setEra, erasError: eras.error, retryEras: eras.retry };
}

export default function AppShell({ children }) {
  const { era, eras, setEra } = useEra();
  const [params] = useSearchParams();
  const search = params.get('era') ? `?era=${params.get('era')}` : '';
  return (
    <div className="v2 flex flex-col md:flex-row">
      <aside className="md:w-[232px] md:min-h-screen border-b md:border-b-0 md:border-r border-[var(--rule)] px-4 py-5 flex md:flex-col gap-6 md:gap-8 md:sticky md:top-0 md:self-start">
        <div>
          <div className="display text-[22px] font-bold leading-none">
            Pit<span className="text-[var(--red)]">wall</span>
          </div>
          <div className="muted text-[13px] mt-1 hidden md:block">Race strategy from real lap data</div>
        </div>
        <nav className="flex md:flex-col gap-1 overflow-x-auto" aria-label="Main">
          {NAV.map((n) => (
            <NavLink
              key={n.to}
              to={`${n.to}${search}`}
              className={({ isActive }) =>
                `rounded-md px-3 py-2 whitespace-nowrap border-l-2 ${
                  isActive ? 'border-[var(--red)] bg-[var(--panel)]' : 'border-transparent hover:bg-[var(--panel)]'
                }`
              }
            >
              <div className="font-medium">{n.label}</div>
              <div className="muted text-[12px] hidden md:block">{n.hint}</div>
            </NavLink>
          ))}
        </nav>
        <label className="md:mt-auto text-[13px] muted flex flex-col gap-1 shrink-0">
          Regulations
          <select value={era || ''} onChange={(e) => setEra(e.target.value)} aria-label="Regulation era">
            {eras.map((e) => (
              <option key={e} value={e}>
                {e === '2026' ? '2026 cars' : `${e} cars`}
              </option>
            ))}
          </select>
        </label>
      </aside>
      <main className="flex-1 min-w-0 px-4 md:px-8 py-6 md:py-8">
        {children}
        <footer className="muted text-[12px] mt-12 pt-4 border-t border-[var(--rule)]">
          Lap data from OpenF1, results from Jolpica (Ergast), tyre allocations from race reports on Wikipedia.{' '}
          <a href="/legacy" className="underline">Old dashboard</a>
        </footer>
      </main>
    </div>
  );
}

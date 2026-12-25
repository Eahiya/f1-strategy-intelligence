import React, { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { getPace, useAsync } from '../api';
import { useEra } from '../components/AppShell';
import { AsyncView } from '../components/States';
import { teamColour } from '../realRace';
import { TOOLTIP } from '../theme';
import { chartRows, forecastLine, leftOutLine, paceLabel, signedPace, teammateLine, wearLine } from '../pace';

function SeasonSwitch({ seasons, season, onPick }) {
  if (seasons.length < 2) return null;
  return (
    <div role="radiogroup" aria-label="Season" className="flex rounded-md border border-[var(--rule-strong)] overflow-hidden w-fit">
      {seasons.map((s) => (
        <button key={s} type="button" role="radio" aria-checked={s === season} onClick={() => onPick(s)}
                className={`px-3 py-1.5 text-[14px] num font-semibold ${
                  s === season ? 'bg-[var(--text)] text-[#0e1114]' : 'text-[var(--muted)] hover:text-[var(--text)]'}`}>
          {s}
        </button>
      ))}
    </div>
  );
}

/** Each team's average gap to the fastest car over the season: a dot with its 80% range. */
function Ranking({ teams, focus, setFocus }) {
  const max = Math.max(...teams.map((t) => t.hi), 0.5);
  const at = (v) => `${(100 * Math.max(0, v)) / max}%`;
  return (
    <ol className="flex flex-col" aria-label="Teams, fastest first">
      {teams.map((t) => (
        <li key={t.team}>
          <button type="button" onClick={() => setFocus(focus === t.team ? null : t.team)} aria-pressed={focus === t.team}
                  className={`w-full grid grid-cols-[150px_1fr_96px] md:grid-cols-[190px_1fr_110px] items-center gap-3 py-2 text-left border-t border-[var(--rule)] ${
                    focus && focus !== t.team ? 'opacity-45' : ''}`}>
            <span className="flex items-center gap-2 text-[15px] min-w-0">
              <span className="inline-block w-3 h-3 rounded-full shrink-0" style={{ background: teamColour(t.team) }} />
              <span className="truncate">{t.team}</span>
            </span>
            <span className="relative h-4" aria-hidden="true">
              <span className="absolute top-1/2 left-0 right-0 border-t border-[var(--rule)]" />
              <span className="absolute top-1/2 -translate-y-1/2 h-1.5 rounded-full opacity-50"
                    style={{ left: at(t.lo), width: `calc(${at(t.hi)} - ${at(t.lo)})`, background: teamColour(t.team) }} />
              <span className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3 h-3 rounded-full border-2 border-[var(--bg)]"
                    style={{ left: at(t.gap), background: teamColour(t.team) }} />
            </span>
            <span className="num text-right text-[14px]">
              {paceLabel(t.gap)}
              <span className="sr-only">, 80% range {t.lo.toFixed(2)} to {t.hi.toFixed(2)} s/lap, {t.races} races</span>
            </span>
          </button>
        </li>
      ))}
    </ol>
  );
}

function Trend({ teams, focus }) {
  const rows = chartRows(teams);
  const shown = (team) => !focus || focus === team;
  const tip = ({ active, payload, label }) => {
    if (!active || !payload?.length) return null;
    const row = rows.find((r) => r.round === label);
    const list = teams.filter((t) => shown(t.team) && row?.[`${t.team}_race`] != null)
      .map((t) => [t.team, row[`${t.team}_race`]]).sort((a, b) => a[1] - b[1]);
    return (
      <div style={TOOLTIP} className="px-3 py-2 text-[13px]">
        <div className="font-semibold">Round {label} · {row?.circuit}</div>
        <div className="muted text-[12px] mb-1">Pace that race, against the leading car&apos;s trend</div>
        {list.map(([team, g]) => (
          <div key={team} className="flex justify-between gap-4">
            <span style={{ color: teamColour(team) }}>{team}</span><span className="num">{signedPace(g)}</span>
          </div>
        ))}
      </div>
    );
  };
  return (
    <ResponsiveContainer width="100%" height={380}>
      <LineChart data={rows} margin={{ top: 12, right: 16, bottom: 24, left: 4 }}>
        <CartesianGrid stroke="#252c33" vertical={false} />
        <XAxis dataKey="round" type="number" domain={['dataMin', 'dataMax']} allowDecimals={false} stroke="#3a434c"
               label={{ value: 'Round', position: 'insideBottom', offset: -14 }} />
        <YAxis reversed stroke="#3a434c" width={58} tickFormatter={(v) => signedPace(v, 1)}
               label={{ value: 'Behind the leading car', angle: -90, position: 'insideLeft', offset: 4, style: { textAnchor: 'middle' } }} />
        <Tooltip content={tip} />
        {teams.map((t) => (
          <Line key={t.team} dataKey={t.team} stroke={teamColour(t.team)} strokeWidth={focus === t.team ? 3 : 2}
                strokeOpacity={shown(t.team) ? 1 : 0.15} dot={false} isAnimationActive={false} />
        ))}
        {teams.filter((t) => shown(t.team)).map((t) => (
          <Line key={`${t.team}_race`} dataKey={`${t.team}_race`} stroke="none" isAnimationActive={false}
                dot={{ r: focus ? 3.5 : 2.5, fill: teamColour(t.team), strokeWidth: 0, fillOpacity: 0.8 }}
                activeDot={false} legendType="none" />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

function Teammates({ pairs }) {
  return (
    <ul className="flex flex-col">
      {pairs.map((p) => (
        <li key={`${p.driver}-${p.teammate}`} className="grid grid-cols-[1fr_auto] md:grid-cols-[190px_1fr_auto] gap-x-4 gap-y-0.5 py-2 border-t border-[var(--rule)] text-[14px]">
          <span className="flex items-center gap-2 muted md:text-[var(--text)]">
            <span className="inline-block w-2.5 h-2.5 rounded-full" style={{ background: teamColour(p.team) }} />{p.team}
          </span>
          <span className="col-span-2 md:col-span-1 order-last md:order-none">{teammateLine(p)}
            <span className="muted num"> (80% range {(-p.hi).toFixed(2)} to {(-p.lo).toFixed(2)})</span></span>
          <span className="muted num text-right whitespace-nowrap">ahead in {p.faster_in} of {p.races}</span>
        </li>
      ))}
    </ul>
  );
}

export default function Pace() {
  const { era } = useEra();
  const [params, setParams] = useSearchParams();
  const season = params.get('season');
  const state = useAsync(() => (era ? getPace(era, season) : Promise.resolve(null)), [era, season]);
  const [focus, setFocus] = useState(null);
  const pick = (s) => { const n = new URLSearchParams(params); n.set('season', s); setParams(n); setFocus(null); };
  return (
    <div className="flex flex-col gap-8 max-w-[1100px]">
      <header>
        <h1 className="text-[40px] md:text-[56px] font-bold leading-[0.95]">Who has the pace?</h1>
        <p className="muted mt-3 reading">
          Race pace on clean laps, with fuel load and tyre age taken out, measured against the rest of the field in
          every race. A team&apos;s pace drifts as it brings upgrades; some cars also suit some tracks, which the
          round-by-round dots show. Ranges hold the true value 80% of the time.
        </p>
      </header>
      <AsyncView state={state} label="Loading pace">
        {(d) => (
          <>
            <SeasonSwitch seasons={d.seasons} season={d.season} onPick={pick} />
            <section aria-labelledby="rank-title">
              <h2 id="rank-title" className="text-[22px] font-semibold">{d.season}: average gap to the fastest car</h2>
              <p className="muted text-[13px] mt-1 mb-3">Over the season&apos;s dry races, per lap. Pick a team to follow it below.</p>
              <Ranking teams={d.teams} focus={focus} setFocus={setFocus} />
            </section>
            <section aria-labelledby="trend-title">
              <h2 id="trend-title" className="text-[22px] font-semibold">Round by round</h2>
              <p className="muted text-[13px] mt-1 mb-3">Lines: each team&apos;s underlying pace. Dots: its pace in that race,
                which can beat the leading car&apos;s line on a good weekend. Fastest at the top.</p>
              <Trend teams={d.teams} focus={focus} />
            </section>
            <section aria-labelledby="mates-title">
              <h2 id="mates-title" className="text-[22px] font-semibold">Teammates</h2>
              <p className="muted text-[13px] mt-1 mb-3">Same car, so the gap is the drivers&apos;. Pairs who raced together at
                least three times.</p>
              <Teammates pairs={d.teammates} />
            </section>
            <section aria-labelledby="checks-title" className="reading">
              <h2 id="checks-title" className="text-[22px] font-semibold">How far to trust it</h2>
              <p className="mt-2 text-[15px]">{forecastLine(d.checks.forecast)}</p>
              <p className="mt-2 text-[15px]">{wearLine(d.checks.team_wear)}</p>
              {leftOutLine(d.checks.races_left_out) && (
                <p className="muted mt-2 text-[13px]">{leftOutLine(d.checks.races_left_out)}</p>
              )}
            </section>
          </>
        )}
      </AsyncView>
    </div>
  );
}

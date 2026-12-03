export const COMPOUND_COLORS = {
  SOFT: '#FF3B30',
  MEDIUM: '#FFD12E',
  HARD: '#EDEDED',
  INTERMEDIATE: '#43B02A',
  WET: '#0067AD',
};

export const COMPOUND_NAMES = { SOFT: 'Soft', MEDIUM: 'Medium', HARD: 'Hard', INTERMEDIATE: 'Inter', WET: 'Wet' };

export const SERIES = ['#E9ECEF', '#6FA8DC', '#B98AE6'];

export const TOOLTIP = { background: '#1c2228', border: '1px solid #3a434c', borderRadius: 6, color: '#e9ecef' };

export function formatRaceTime(s) {
  if (s == null || !Number.isFinite(s)) return '–';
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = (s % 60).toFixed(1).padStart(4, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
}

export const formatGap = (s) => (s == null ? '–' : `+${Math.max(0, s).toFixed(1)} s`);

/** Clock time without tenths, e.g. 1:15:55, for ranges where tenths are noise. */
export function formatClock(s) {
  if (s == null || !Number.isFinite(s)) return '–';
  const t = Math.round(s);
  const h = Math.floor(t / 3600);
  const m = Math.floor((t % 3600) / 60);
  const sec = String(t % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
}

/** Plans closer than this on average are presented as a tie (matches the backend explanation). */
export const TIE_S = 0.5;
export const formatPct = (p, digits = 0) => (p == null ? '–' : `${(p * 100).toFixed(digits)}%`);
export const formatSec = (s, digits = 1) => (s == null ? '–' : `${s.toFixed(digits)} s`);

export function planName(r) {
  const comps = r.compounds.map((c) => COMPOUND_NAMES[c]).join(' → ');
  return `${r.stops}-stop · ${comps}`;
}

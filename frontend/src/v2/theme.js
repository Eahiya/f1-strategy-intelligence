export const COMPOUND_COLORS = {
  SOFT: '#FF3B30',
  MEDIUM: '#FFD12E',
  HARD: '#EDEDED',
  INTERMEDIATE: '#43B02A',
  WET: '#0067AD',
};

export const COMPOUND_NAMES = { SOFT: 'Soft', MEDIUM: 'Medium', HARD: 'Hard', INTERMEDIATE: 'Inter', WET: 'Wet' };

export const SERIES = ['#E7E9EC', '#7FB2E5', '#C79BF2'];

export function formatRaceTime(s) {
  if (s == null || !Number.isFinite(s)) return '–';
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = (s % 60).toFixed(1).padStart(4, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
}

export const formatGap = (s) => (s == null ? '–' : s < 0.05 ? 'fastest' : `+${s.toFixed(1)} s`);
export const formatPct = (p, digits = 0) => (p == null ? '–' : `${(p * 100).toFixed(digits)}%`);
export const formatSec = (s, digits = 1) => (s == null ? '–' : `${s.toFixed(digits)} s`);

export function planName(r) {
  const comps = r.compounds.map((c) => COMPOUND_NAMES[c]).join(' → ');
  return `${r.stops}-stop · ${comps}`;
}

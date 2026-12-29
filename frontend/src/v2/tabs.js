// The Strategy Lab's tabs. The open tab lives in the URL (?tab=) so a link can point at one.

export const TABS = [
  { id: 'plan', label: 'Plan' },
  { id: 'watch', label: 'Watch' },
  { id: 'compare', label: 'Compare' },
  { id: 'craft', label: 'Race craft' },
];

/** The tab to open for these search params. Links made before tabs existed open on what they shared. */
export function pickTab(params) {
  const tab = params.get('tab');
  if (TABS.some((t) => t.id === tab)) return tab;
  if (params.has('plan') || params.has('vs')) return 'compare';
  if (params.has('race')) return 'watch';
  return 'plan';
}

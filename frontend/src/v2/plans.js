import { TIE_S } from './theme';

/** True when b runs a's tyres in the reverse order (S-M against M-S). */
export function isMirror(a, b) {
  const fwd = a.compounds.join();
  return b.compounds.join() !== fwd && [...b.compounds].reverse().join() === fwd;
}

/** Plans after the best, with each plan's near-identical reversed twin folded into it. The best plan's twin is
 *  dropped, since the recommendation card already says "either order". */
export function groupMirrors(ranked) {
  const used = new Set();
  const twin = (i) => ranked.findIndex((r, j) => j > i && !used.has(j) && isMirror(ranked[i], r)
                                                 && r.gap_to_best - ranked[i].gap_to_best < TIE_S);
  const out = [];
  ranked.forEach((r, i) => {
    if (used.has(i)) return;
    const j = twin(i);
    if (j >= 0) used.add(j);
    if (i > 0) out.push({ ...r, reversed: j >= 0 ? ranked[j] : null });
  });
  return out;
}

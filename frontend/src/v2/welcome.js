// Whether this browser has dismissed the Strategy Lab's first-visit guide. Storage can be missing or blocked
// (private modes, embedded previews): then the guide shows and dismissing it lasts for this page only.

export const WELCOME_KEY = 'pitwall.welcome.seen';

export function seenWelcome(storage) {
  try { return storage?.getItem(WELCOME_KEY) === '1'; } catch { return false; }
}

export function markWelcomeSeen(storage) {
  try { storage?.setItem(WELCOME_KEY, '1'); } catch { /* not kept: shows again next visit */ }
}

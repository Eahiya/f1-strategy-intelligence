import React, { useState } from 'react';
import { markWelcomeSeen, seenWelcome } from '../welcome';

const storage = () => (typeof window === 'undefined' ? undefined : window.localStorage);

/** A short first-visit guide to the Strategy Lab, dismissed for good once closed. */
export default function Welcome({ onWatch }) {
  const [open, setOpen] = useState(() => !seenWelcome(storage()));
  if (!open) return null;
  const close = () => { markWelcomeSeen(storage()); setOpen(false); };
  return (
    <aside className="panel p-4 md:p-5 border-l-2 border-l-[var(--red)] flex flex-col md:flex-row md:items-center gap-3 md:gap-6"
           aria-label="How to use the Strategy Lab" data-testid="welcome">
      <p className="reading text-[15px] leading-relaxed m-0">
        Pitwall raced this Grand Prix 2,000 times on a tyre model fitted to real lap data, to find the fastest
        strategy. Drag the <strong>What if</strong> sliders to change the conditions, or open <strong>Watch</strong> to
        see one of those races play out.
      </p>
      <div className="flex gap-2 shrink-0">
        <button type="button" className="btn btn-primary" onClick={() => { close(); onWatch(); }}>Watch a race</button>
        <button type="button" className="btn" onClick={close}>Got it</button>
      </div>
    </aside>
  );
}

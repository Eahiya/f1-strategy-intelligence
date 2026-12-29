import React from 'react';

/** The longer explanation behind a section's one-line intro, closed until asked for. */
export default function About({ children }) {
  return (
    <details className="mt-2 text-[14px] group">
      <summary className="cursor-pointer text-[var(--muted)] hover:text-[var(--text)] w-fit select-none">How this works</summary>
      <p className="muted reading mt-2 leading-relaxed">{children}</p>
    </details>
  );
}

import React, { useState } from 'react';

/** Copies a link to this exact scenario: circuit, what-ifs, own plan, head-to-head and the race on screen. */
export default function CopyLink({ circuit }) {
  const [done, setDone] = useState(null);
  const copy = async () => {
    const url = new URL(window.location.href);
    url.searchParams.set('circuit', circuit);   // the default circuit is not always in the address
    try {
      await navigator.clipboard.writeText(url.toString());
      setDone('Link copied');
    } catch {
      window.prompt('Copy this link', url.toString());
      setDone(null);
      return;
    }
    setTimeout(() => setDone(null), 2500);
  };
  return (
    <button type="button" className="btn" onClick={copy} aria-live="polite">
      {done || 'Copy link to this scenario'}
    </button>
  );
}

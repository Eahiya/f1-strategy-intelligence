import { useEffect, useRef, useState } from 'react';

const MS_PER_LAP = 700; // playback speed: a 57-lap race takes about 40 s
const reducedMotion = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

/** Race clock (seconds of race time) that plays once per new race, and can be paused, replayed or
 *  moved to the end of any lap. */
export default function usePlayback(end, raceLaps, key) {
  const [t, setT] = useState(end);
  const [playing, setPlaying] = useState(false);
  const last = useRef(null);
  useEffect(() => {
    if (!end) return;
    if (reducedMotion()) { setT(end); setPlaying(false); } else { setT(0); setPlaying(true); }
  }, [end, key]);
  useEffect(() => {
    if (!playing) return undefined;
    const speed = end / (raceLaps * MS_PER_LAP);       // race seconds per real millisecond
    let frame;
    const tick = (now) => {
      const dt = last.current == null ? 0 : now - last.current;
      last.current = now;
      setT((x) => {
        const next = x + dt * speed;
        if (next >= end) { setPlaying(false); return end; }
        return next;
      });
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => { cancelAnimationFrame(frame); last.current = null; };
  }, [playing, end, raceLaps]);
  const toggle = () => {
    if (playing) setPlaying(false);
    else { if (t >= end) setT(0); setPlaying(true); }
  };
  return { t, playing, toggle, seek: (x) => { setPlaying(false); setT(x); } };
}

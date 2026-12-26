import { useEffect, useRef, useState } from 'react';
import { DEFAULT_SPEED, playbackRate } from '../playback';

const reducedMotion = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

/** Race clock (seconds of race time) that plays once per new race at the chosen speed (real pace by default),
 *  and can be paused, replayed, sped up or moved to the end of any lap. */
export default function usePlayback(end, raceLaps, key) {
  const [t, setT] = useState(end);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(DEFAULT_SPEED);
  const last = useRef(null);
  useEffect(() => {
    if (!end) return;
    if (reducedMotion()) { setT(end); setPlaying(false); } else { setT(0); setPlaying(true); }
  }, [end, key]);
  useEffect(() => {
    if (!playing) return undefined;
    const rate = playbackRate(speed, end, raceLaps);     // race seconds per real millisecond
    let frame;
    const tick = (now) => {
      const dt = last.current == null ? 0 : now - last.current;
      last.current = now;
      setT((x) => {
        const next = x + dt * rate;
        if (next >= end) { setPlaying(false); return end; }
        return next;
      });
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => { cancelAnimationFrame(frame); last.current = null; };
  }, [playing, end, raceLaps, speed]);
  const toggle = () => {
    if (playing) setPlaying(false);
    else { if (t >= end) setT(0); setPlaying(true); }
  };
  return { t, playing, toggle, speed, setSpeed, seek: (x) => { setPlaying(false); setT(x); } };
}

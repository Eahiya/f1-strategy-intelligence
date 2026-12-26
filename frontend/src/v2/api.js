import { useCallback, useEffect, useState } from 'react';

export const API_URL = (import.meta.env.REACT_APP_API_URL || 'http://localhost:8000').replace(/\/$/, '');

async function request(path, options = {}) {
  let res;
  try {
    res = await fetch(`${API_URL}/api/v2${path}`, {
      headers: { 'Content-Type': 'application/json' },
      ...options,
    });
  } catch {
    throw new Error(`Can't reach the strategy server at ${API_URL}. Check that the backend is running.`);
  }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(body.detail)
      ? body.detail.map((d) => d.msg).join('; ')
      : body.detail || `Request failed (${res.status})`;
    throw new Error(detail);
  }
  return body;
}

const qs = (params) => `?${new URLSearchParams(params).toString()}`;

export const getEras = () => request('/eras');
export const getCircuits = (era) => request(`/circuits${qs({ era })}`);
export const getDegradation = (era, id) => request(`/circuits/${id}/degradation${qs({ era })}`);
export const getTrack = (id) => request(`/circuits/${id}/track`);
export const getRaceTrace = (season, round) => request(`/races/${season}/${round}/trace`);
export const optimize = (body) => request('/strategy/optimize', { method: 'POST', body: JSON.stringify(body) });
export const simulateStrategy = (body) => request('/strategy/simulate', { method: 'POST', body: JSON.stringify(body) });
export const comparePlans = (body) => request('/strategy/compare', { method: 'POST', body: JSON.stringify(body) });
export const sampleRace = (body) => request('/strategy/sample-race', { method: 'POST', body: JSON.stringify(body) });
export const getRaces = (era) => request(`/races${qs({ era })}`);
export const getReplay = (season, round) => request(`/races/${season}/${round}/replay`);
export const getReport = () => request('/model/report');
export const undercut = (body) => request('/strategy/undercut', { method: 'POST', body: JSON.stringify(body) });
export const raceField = (body) => request('/strategy/field', { method: 'POST', body: JSON.stringify(body) });
export const rankField = (body) => request('/strategy/field/rank', { method: 'POST', body: JSON.stringify(body) });
export const getPace = (era, season) => request(`/pace${qs(season ? { era, season } : { era })}`);

/** Run an async function when deps change; exposes data/error/loading and a retry. */
export function useAsync(fn, deps) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const [attempt, setAttempt] = useState(0);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(fn, deps);
  useEffect(() => {
    let live = true;
    setState((s) => ({ data: s.data, error: null, loading: true }));
    run()
      .then((data) => live && setState({ data, error: null, loading: false }))
      .catch((error) => live && setState({ data: null, error, loading: false }));
    return () => {
      live = false;
    };
  }, [run, attempt]);
  return { ...state, retry: () => setAttempt((a) => a + 1) };
}

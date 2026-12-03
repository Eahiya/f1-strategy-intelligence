import React from 'react';

export function LoadingState({ label = 'Loading' }) {
  return (
    <div className="muted py-10 flex items-center gap-3" role="status" aria-live="polite">
      <span className="inline-block w-3 h-3 rounded-full bg-[var(--muted)] animate-pulse" />
      {label}…
    </div>
  );
}

export function ErrorState({ error, onRetry }) {
  return (
    <div data-testid="error-state" className="panel p-5 my-4 border-[var(--bad)]" role="alert">
      <div className="font-medium">This view couldn't load.</div>
      <div className="muted mt-1">{error?.message || String(error)}</div>
      {onRetry && (
        <button type="button" className="btn mt-3" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

export function AsyncView({ state, label, children }) {
  if (state.error) return <ErrorState error={state.error} onRetry={state.retry} />;
  if (state.loading && !state.data) return <LoadingState label={label} />;
  if (!state.data) return null;
  return children(state.data);
}

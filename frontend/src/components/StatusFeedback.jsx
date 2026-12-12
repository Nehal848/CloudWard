import { Link } from 'react-router-dom';

export function ApiErrorBanner({ error, onRetry }) {
  if (!error) return null;
  return (
    <div
      role="alert"
      className="rounded-2xl bg-critBg border border-critBorder p-4 flex flex-wrap items-center justify-between gap-3"
    >
      <div className="space-y-1">
        <div className="title-4 text-critText">
          Backend error ({error.code}{error.status ? ` · HTTP ${error.status}` : ''})
        </div>
        <p className="caption-2 text-critText">{error.message}</p>
      </div>
      <div className="flex items-center gap-2">
        {error.status === 401 && (
          <Link to="/login" className="btn-secondary button-sm">
            Sign in again
          </Link>
        )}
        {onRetry && (
          <button type="button" onClick={onRetry} className="btn-primary button-sm">
            Retry
          </button>
        )}
      </div>
    </div>
  );
}

export function LoadingCard({ message = 'Loading live CloudWard data...' }) {
  return (
    <div className="bg-card border border-line rounded-2xl p-6 space-y-3" role="status" aria-live="polite">
      <div className="caption-2 font-mono text-inkMuted">{message}</div>
      <div className="h-4 w-1/3 rounded bg-inset skeleton-block" />
      <div className="h-12 w-full rounded-lg bg-inset skeleton-block" />
    </div>
  );
}

export function EmptyStateCard({ title, message }) {
  return (
    <div className="rounded-xl bg-inset border border-line p-5 text-center space-y-1">
      <div className="title-4 text-inkPrimary">{title}</div>
      <p className="caption-2 text-inkSecondary">{message}</p>
    </div>
  );
}

export function ViewerReadOnlyBanner({ isFinOps, apiConnected }) {
  if (isFinOps || !apiConnected) return null;
  return (
    <div
      role="status"
      className="rounded-xl bg-inset border border-lineStrong px-4 py-3 caption-2 text-inkSecondary"
    >
      Signed in as <strong className="text-navyDeep">Viewer (read-only)</strong>. Mutation actions are hidden in UI and independently rejected with HTTP 403 by the backend.
    </div>
  );
}

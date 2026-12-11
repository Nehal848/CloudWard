import { Link } from 'react-router-dom';

export default function NotFoundPage() {
  return (
    <div className="pt-40 pb-28 px-4 sm:px-6 max-w-2xl mx-auto text-center space-y-6">
      <div className="inline-flex items-center justify-center">
        <svg width="160" height="80" viewBox="0 0 160 80" fill="none" aria-hidden="true">
          <ellipse cx="80" cy="40" rx="72" ry="22" stroke="#1D4ED8" strokeOpacity="0.35" strokeWidth="1.5" />
          <ellipse cx="80" cy="40" rx="50" ry="14" stroke="#0B2259" strokeOpacity="0.55" strokeWidth="1.5" />
          <circle cx="80" cy="40" r="5" fill="#0B2259" />
        </svg>
      </div>
      <div className="caption-3 font-mono text-cobalt uppercase tracking-wider">Error 404</div>
      <h1 className="heading-2 text-inkPrimary">Page not found</h1>
      <p className="body-3 text-inkSecondary">
        The route you requested does not exist in Cloud Resource Cost Watch. Return to Overview to explore the architecture or run the live simulator.
      </p>
      <div className="pt-2">
        <Link to="/" className="inline-flex items-center gap-2 btn-primary button-md">
          <span>Return to Overview</span>
        </Link>
      </div>
    </div>
  );
}

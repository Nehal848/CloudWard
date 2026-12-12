import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

const MODAL_CONTENT = {
  privacy: {
    title: 'Privacy policy',
    paragraphs: [
      'CloudWard runs entirely inside your own AWS account or local workspace. Cost and Usage Report Parquet files remain in your KMS encrypted S3 bucket and never leave your environment.',
      'Local demo tokens remain scoped to your browser session and are separated from production Amazon Cognito authentication.',
    ],
  },
  terms: {
    title: 'Terms of use',
    paragraphs: [
      'The CloudWard architecture and deployment templates are provided for self hosted execution in your AWS account. You retain full ownership of IAM roles, KMS keys, and budget rules.',
    ],
  },
};

export default function Footer() {
  const [modalKey, setModalKey] = useState(null);
  const { auth } = useAuth();

  useEffect(() => {
    function onKeyDown(e) {
      if (e.key === 'Escape' && modalKey) setModalKey(null);
    }
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [modalKey]);

  const active = modalKey ? MODAL_CONTENT[modalKey] : null;

  return (
    <>
      <footer className="py-12 px-4 sm:px-6 bg-card border-t border-line mt-auto">
        <div className="max-w-6xl mx-auto flex flex-col md:flex-row items-start md:items-center justify-between gap-6">
          <div className="space-y-1">
            <div className="title-4 text-inkPrimary">CloudWard</div>
            <p className="caption-2 text-inkMuted">
              Daily AWS spend clarity and SHA 256 deduplicated alerts for shared accounts.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-4 caption-1 text-inkSecondary">
            <Link to="/" className="hover:text-inkPrimary transition-colors duration-300">Overview</Link>
            {auth.signedIn ? (
              <>
                <Link to="/admin" className="hover:text-inkPrimary transition-colors duration-300">Budgets</Link>
                <Link to="/alerts" className="hover:text-inkPrimary transition-colors duration-300">Alerts</Link>
                <Link to="/finops" className="hover:text-inkPrimary transition-colors duration-300">FinOps</Link>
                <Link to="/intelligence" className="hover:text-inkPrimary transition-colors duration-300">Intelligence</Link>
                <Link to="/architecture" className="hover:text-inkPrimary transition-colors duration-300">Architecture</Link>
                <Link to="/simulator" className="hover:text-inkPrimary transition-colors duration-300">Simulator</Link>
                <Link to="/docs" className="hover:text-inkPrimary transition-colors duration-300">Docs</Link>
              </>
            ) : (
              <Link to="/login" className="hover:text-inkPrimary transition-colors duration-300">Sign in</Link>
            )}
            <button
              type="button"
              onClick={() => setModalKey('privacy')}
              className="hover:text-inkPrimary transition-colors duration-300 focus-visible:outline-2 focus-visible:outline-cobalt rounded"
            >
              Privacy policy
            </button>
            <button
              type="button"
              onClick={() => setModalKey('terms')}
              className="hover:text-inkPrimary transition-colors duration-300 focus-visible:outline-2 focus-visible:outline-cobalt rounded"
            >
              Terms of use
            </button>
            <Link to="/404" className="hover:text-inkPrimary transition-colors duration-300">404 view</Link>
          </div>
        </div>
      </footer>

      {active && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="modal-title"
          onClick={(e) => {
            if (e.target === e.currentTarget) setModalKey(null);
          }}
          className="fixed inset-0 z-50 bg-navyDeep/35 backdrop-blur-sm p-4 flex items-center justify-center"
        >
          <div className="bg-card border border-lineStrong rounded-2xl p-6 max-w-lg w-full space-y-4 shadow-lg">
            <div className="flex items-center justify-between gap-4">
              <h2 id="modal-title" className="heading-5 text-inkPrimary">{active.title}</h2>
              <button
                type="button"
                aria-label="Close dialog"
                onClick={() => setModalKey(null)}
                className="w-8 h-8 rounded-lg bg-inset border border-line inline-flex items-center justify-center text-inkPrimary hover:bg-line transition-colors duration-300 focus-visible:outline-2 focus-visible:outline-cobalt"
              >
                <svg width="16" height="16" viewBox="0 0 256 256" fill="none" stroke="currentColor" strokeWidth="22" strokeLinecap="round" aria-hidden="true">
                  <line x1="200" y1="56" x2="56" y2="200" />
                  <line x1="200" y1="200" x2="56" y2="56" />
                </svg>
              </button>
            </div>
            <div className="body-6 text-inkSecondary space-y-3">
              {active.paragraphs.map((p, i) => (
                <p key={i}>{p}</p>
              ))}
            </div>
            <div className="pt-2">
              <button type="button" onClick={() => setModalKey(null)} className="btn-primary button-sm">
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

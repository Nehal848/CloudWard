import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

export default function LoginPage() {
  const { auth, login, logout } = useAuth();
  const navigate = useNavigate();

  const [email, setEmail] = useState(auth.signedIn ? auth.email : 'finops.lead@campuslab.edu');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState(auth.role || 'FinOps');
  const [error, setError] = useState('');

  function handleSubmit(e) {
    e.preventDefault();
    const cleanEmail = email.trim();
    if (!cleanEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      setError('Enter a valid work email address such as finops.lead@campuslab.edu.');
      return;
    }
    if (password.length < 6) {
      setError('Enter a password of at least 6 characters (or use a quick demo sign-in below).');
      return;
    }
    setError('');
    login({ email: cleanEmail, role });
    navigate('/admin');
  }

  function handleQuickDemo(demoEmail, demoRole) {
    setError('');
    login({ email: demoEmail, role: demoRole });
    navigate('/admin');
  }

  return (
    <div className="pt-32 pb-20 px-4 sm:px-6 max-w-xl mx-auto space-y-8">
      <header className="text-center space-y-3">
        <div className="inline-flex items-center justify-center">
          <svg width="140" height="60" viewBox="0 0 140 60" fill="none" aria-hidden="true">
            <ellipse cx="70" cy="30" rx="64" ry="18" stroke="#1D4ED8" strokeOpacity="0.28" strokeWidth="1.5" />
            <ellipse cx="70" cy="30" rx="42" ry="11" stroke="#0B2259" strokeOpacity="0.48" strokeWidth="1.5" />
            <circle cx="70" cy="30" r="4.5" fill="#0B2259" />
          </svg>
        </div>
        <div className="caption-3 font-mono text-cobalt uppercase tracking-wider">Amazon Cognito</div>
        <h1 className="heading-2 text-inkPrimary">Sign in to Cost Watch</h1>
        <p className="body-3 text-inkSecondary">
          Authenticate as a FinOps lead or read-only Viewer to access the Admin Console.
        </p>
      </header>

      <div className="bg-card border border-lineStrong rounded-2xl p-6 sm:p-8 space-y-6 shadow-sm">
        {auth.signedIn && (
          <div className="rounded-xl bg-calmBg border border-calmBorder p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="caption-2 text-calmText font-mono">
              Signed in as {auth.email} ({auth.role})
            </div>
            <div className="flex items-center gap-2">
              <Link to="/admin" className="btn-primary button-xsm">Go to Admin</Link>
              <button type="button" onClick={logout} className="btn-secondary button-xsm">Sign out</button>
            </div>
          </div>
        )}

        <form onSubmit={handleSubmit} noValidate className="space-y-4">
          <div>
            <label htmlFor="login-email" className="block caption-3 text-inkPrimary mb-1">Work email</label>
            <input
              id="login-email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="finops.lead@campuslab.edu"
              className="w-full rounded-lg bg-subtle border border-lineStrong px-3 py-2.5 body-6 text-inkPrimary placeholder:text-inkMuted focus-visible:outline-2 focus-visible:outline-cobalt"
            />
          </div>

          <div>
            <label htmlFor="login-password" className="block caption-3 text-inkPrimary mb-1">Password</label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter at least 6 characters"
              className="w-full rounded-lg bg-subtle border border-lineStrong px-3 py-2.5 body-6 text-inkPrimary placeholder:text-inkMuted focus-visible:outline-2 focus-visible:outline-cobalt"
            />
          </div>

          <div>
            <label htmlFor="login-role" className="block caption-3 text-inkPrimary mb-1">Cognito user group</label>
            <select
              id="login-role"
              value={role}
              onChange={(e) => setRole(e.target.value)}
              className="w-full rounded-lg bg-subtle border border-lineStrong px-3 py-2.5 body-6 font-mono text-inkPrimary focus-visible:outline-2 focus-visible:outline-cobalt"
            >
              <option value="FinOps">FinOps (read and write · finops-token)</option>
              <option value="Viewer">Viewer (read only · viewer-token)</option>
            </select>
          </div>

          {error && (
            <p role="status" aria-live="polite" className="caption-4 text-critText">
              {error}
            </p>
          )}

          <button type="submit" className="w-full btn-primary button-md">
            Sign in to Admin Console
          </button>
        </form>

        <div className="rounded-xl bg-inset border border-line p-4 space-y-3">
          <div className="caption-3 font-mono text-navyDeep">Quick offline demo access</div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <button
              type="button"
              onClick={() => handleQuickDemo('finops.lead@campuslab.edu', 'FinOps')}
              className="btn-secondary button-sm w-full"
            >
              Demo as FinOps Lead
            </button>
            <button
              type="button"
              onClick={() => handleQuickDemo('viewer@campuslab.edu', 'Viewer')}
              className="btn-secondary button-sm w-full"
            >
              Demo as Viewer
            </button>
          </div>
          <p className="caption-5 text-inkMuted">
            Maps locally to Bearer tokens <span className="font-mono text-navyDeep">finops-token</span> and{' '}
            <span className="font-mono text-navyDeep">viewer-token</span>; on AWS this uses Amazon Cognito User Pool groups.
          </p>
        </div>
      </div>
    </div>
  );
}

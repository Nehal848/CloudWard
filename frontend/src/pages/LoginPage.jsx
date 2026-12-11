import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import OrbitalVortexCanvas from '../components/OrbitalVortexCanvas';
import { useAuth } from '../context/AuthContext';
import { cardMotionProps } from '../utils/cardMotion';

export default function LoginPage() {
  const { auth, login, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const redirectTo = location.state?.from || '/admin';

  const [email, setEmail] = useState(auth.signedIn ? auth.email : 'finops.lead@campuslab.edu');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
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
      setError('Enter a password of at least 6 characters (or use a quick demo button below).');
      return;
    }
    setError('');
    login({ email: cleanEmail, role });
    navigate(redirectTo, { replace: true });
  }

  function handleQuickDemo(demoEmail, demoRole) {
    setError('');
    login({ email: demoEmail, role: demoRole });
    navigate(redirectTo, { replace: true });
  }

  return (
    <section className="relative min-h-[calc(100vh-88px)] pt-32 pb-20 px-4 sm:px-6 overflow-hidden bg-ground flex items-center">
      <OrbitalVortexCanvas />

      <div className="relative z-10 max-w-5xl mx-auto w-full grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
        {/* Left Column: Brand & Cognito Security Overview */}
        <div className="lg:col-span-5 space-y-6">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-card/90 backdrop-blur-sm border border-line caption-3 text-navyMid">
            <span className="w-2 h-2 rounded-full bg-cobalt" />
            <span>Amazon Cognito · Role Based Access</span>
          </div>

          <h1 className="heading-2 hero-heading-gradient">
            Sign in to unlock<br />Cost Watch
          </h1>

          <p className="body-3 text-inkSecondary bg-ground/80 backdrop-blur-sm rounded-xl p-3 border border-line/70">
            Authenticate to inspect the 9 step serverless pipeline, run the lab_ml SHA 256 simulator, and manage project budgets.
          </p>

          <div className="space-y-3">
            <div
              {...cardMotionProps}
              className="cloud-hover-card rounded-xl bg-card/90 backdrop-blur-sm border border-line p-4 space-y-1"
            >
              <div className="title-4 text-inkPrimary flex items-center justify-between">
                <span>FinOps Lead group</span>
                <span className="caption-5 font-mono text-cobalt bg-inset px-2 py-0.5 rounded">Read &amp; Write</span>
              </div>
              <p className="caption-2 text-inkSecondary">
                Update DynamoDB budgets, run daily checks, and triage unassigned AWS spend.
              </p>
            </div>

            <div
              {...cardMotionProps}
              className="cloud-hover-card rounded-xl bg-card/90 backdrop-blur-sm border border-line p-4 space-y-1"
            >
              <div className="title-4 text-inkPrimary flex items-center justify-between">
                <span>Viewer group</span>
                <span className="caption-5 font-mono text-inkSecondary bg-inset px-2 py-0.5 rounded">Read Only</span>
              </div>
              <p className="caption-2 text-inkSecondary">
                Explore spend forecasts, cost drivers, and alert history with write endpoints locked.
              </p>
            </div>
          </div>
        </div>

        {/* Right Column: Clean White Auth Card */}
        <div
          {...cardMotionProps}
          className="cloud-hover-card lg:col-span-7 bg-card/95 backdrop-blur-md border border-lineStrong rounded-3xl p-6 sm:p-8 shadow-sm space-y-6"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 pb-4 border-b border-line">
            <div>
              <h2 className="heading-5 text-inkPrimary">Account sign in</h2>
              <p className="caption-2 text-inkMuted">Enter credentials or launch an instant offline demo session</p>
            </div>
            <Link to="/" className="caption-3 text-cobalt hover:underline">
              &larr; Back to landing
            </Link>
          </div>

          {auth.signedIn && (
            <div className="rounded-xl bg-calmBg border border-calmBorder p-4 flex flex-wrap items-center justify-between gap-3">
              <div className="caption-2 text-calmText font-mono">
                Active session: {auth.email} ({auth.role})
              </div>
              <div className="flex items-center gap-2">
                <Link to="/admin" className="btn-primary button-xsm">Open console</Link>
                <button type="button" onClick={logout} className="btn-secondary button-xsm">Sign out</button>
              </div>
            </div>
          )}

          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            <div>
              <label htmlFor="login-email" className="block caption-3 text-inkPrimary mb-1.5">Work email</label>
              <input
                id="login-email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="finops.lead@campuslab.edu"
                className="w-full rounded-xl bg-subtle border border-lineStrong px-3.5 py-2.5 body-6 text-inkPrimary placeholder:text-inkMuted focus-visible:outline-2 focus-visible:outline-cobalt"
              />
            </div>

            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label htmlFor="login-password" className="caption-3 text-inkPrimary">Password</label>
                <button
                  type="button"
                  onClick={() => setShowPassword((s) => !s)}
                  className="caption-4 text-cobalt hover:underline"
                >
                  {showPassword ? 'Hide' : 'Show'}
                </button>
              </div>
              <input
                id="login-password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Minimum 6 characters"
                className="w-full rounded-xl bg-subtle border border-lineStrong px-3.5 py-2.5 body-6 text-inkPrimary placeholder:text-inkMuted focus-visible:outline-2 focus-visible:outline-cobalt"
              />
            </div>

            <div className="space-y-1.5">
              <span className="block caption-3 text-inkPrimary">Select Cognito group</span>
              <div className="grid grid-cols-2 gap-3">
                {[
                  { id: 'FinOps', title: 'FinOps Lead', token: 'finops-token' },
                  { id: 'Viewer', title: 'Viewer', token: 'viewer-token' },
                ].map((opt) => {
                  const active = role === opt.id;
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => setRole(opt.id)}
                      className={`text-left rounded-xl p-3 border transition-colors duration-300 ${
                        active ? 'bg-inset border-navyMid' : 'bg-subtle border-line hover:bg-inset'
                      }`}
                    >
                      <div className="title-4 text-inkPrimary">{opt.title}</div>
                      <div className="caption-5 font-mono text-inkMuted">{opt.token}</div>
                    </button>
                  );
                })}
              </div>
            </div>

            {error && (
              <p role="status" aria-live="polite" className="caption-4 text-critText">
                {error}
              </p>
            )}

            <button type="submit" className="w-full btn-primary button-md inline-flex items-center justify-center gap-2">
              <span>Sign in to Cost Watch</span>
              <span aria-hidden="true">&rarr;</span>
            </button>
          </form>

          <div className="rounded-2xl bg-inset border border-line p-4 space-y-3">
            <div className="flex items-center justify-between">
              <span className="caption-3 font-mono text-navyDeep">Instant offline demo sign in</span>
              <span className="caption-5 text-inkMuted">No password required</span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <button
                type="button"
                onClick={() => handleQuickDemo('finops.lead@campuslab.edu', 'FinOps')}
                className="btn-secondary button-sm w-full"
              >
                Continue as FinOps Lead
              </button>
              <button
                type="button"
                onClick={() => handleQuickDemo('viewer@campuslab.edu', 'Viewer')}
                className="btn-secondary button-sm w-full"
              >
                Continue as Viewer
              </button>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

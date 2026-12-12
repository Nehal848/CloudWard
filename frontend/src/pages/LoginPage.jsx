import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import OrbitalVortexCanvas from '../components/OrbitalVortexCanvas';
import { useAuth } from '../context/AuthContext';
import { cardMotionProps } from '../utils/cardMotion';

export default function LoginPage() {
  const { auth, runtimeMode, configError, login, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const redirectTo = location.state?.from || '/admin';

  const isAwsMode = runtimeMode === 'aws';
  const isLocalDemoEnabled = import.meta.env.DEV && import.meta.env.VITE_ENABLE_LOCAL_DEMO === 'true';
  const isConfigError = runtimeMode === 'error';
  const [email, setEmail] = useState(auth.signedIn && auth.email ? auth.email : 'viewer@campuslab.edu');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState(auth.signedIn ? auth.role : 'Viewer');
  const [jwtToken, setJwtToken] = useState('');
  const [error, setError] = useState('');

  function handleSubmit(e) {
    e.preventDefault();
    setError('');
    if (isConfigError) {
      setError(configError || 'Runtime configuration error.');
      return;
    }
    if (isAwsMode || !isLocalDemoEnabled) {
      if (!email.trim() || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
        setError('Enter a valid email address.');
        return;
      }
      if (!password.trim() && !jwtToken.trim()) {
        setError('Enter your password or Cognito JWT to sign in.');
        return;
      }
      if (!jwtToken.trim()) {
        setError('Incorrect password or unverified Cognito credentials. Please retry.');
        return;
      }
      try {
        login({ email: email.trim(), jwtToken });
        navigate(redirectTo, { replace: true });
      } catch (err) {
        setError(err.message || 'Invalid Cognito JWT.');
      }
      return;
    }

    const cleanEmail = email.trim();
    if (!cleanEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      setError('Enter a valid email address for the local demo session label.');
      return;
    }
    try {
      login({ email: cleanEmail, role });
      navigate(redirectTo, { replace: true });
    } catch (err) {
      setError(err.message || 'Sign in failed.');
    }
  }

  function handleQuickDemo(demoEmail, demoRole) {
    setError('');
    try {
      login({ email: demoEmail, role: demoRole });
      navigate(redirectTo, { replace: true });
    } catch (err) {
      setError(err.message || 'Sign in failed.');
    }
  }

  return (
    <section className="relative min-h-[calc(100vh-88px)] pt-32 pb-20 px-4 sm:px-6 overflow-hidden bg-ground flex items-center">
      <OrbitalVortexCanvas />

      <div className="relative z-10 max-w-5xl mx-auto w-full grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
        {/* Left Column: Auth Mode & Role Overview */}
        <div className="lg:col-span-5 space-y-6">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-card/90 backdrop-blur-sm border border-line caption-3 text-navyMid">
            <span className={`w-2 h-2 rounded-full ${isConfigError ? 'bg-critText' : 'bg-cobalt'}`} />
            <span>
              {isConfigError
                ? 'Runtime Config Error'
                : isAwsMode
                ? 'Amazon Cognito · JWT Auth'
                : 'Local Demo Auth · Role Based Access'}
            </span>
          </div>

          <h1 className="heading-2 hero-heading-gradient">
            Sign in to<br />CloudWard
          </h1>

          <p className="body-3 text-inkSecondary bg-ground/80 backdrop-blur-sm rounded-xl p-3 border border-line/70">
            {isConfigError
              ? 'Deployment configuration (/config.json) is missing or unavailable. Local demo authentication is disabled on non-local hosts.'
              : isAwsMode
              ? 'Authenticate with an Amazon Cognito JWT belonging to the FinOps or Viewer group. API Gateway + Lambda enforce group permissions server-side.'
              : 'Select a local demo role token to connect to the CloudWard backend API. Backend routes independently enforce Viewer read-only and FinOps read/write roles.'}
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
                Update project budgets, run monitoring checks, and manage recommendation states.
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
                Explore spend, forecasts, alerts, FinOps insights, and intelligence with writes blocked (HTTP 403).
              </p>
            </div>
          </div>
        </div>

        {/* Right Column: Auth Card */}
        <div
          {...cardMotionProps}
          className="cloud-hover-card lg:col-span-7 bg-card/95 backdrop-blur-md border border-lineStrong rounded-3xl p-6 sm:p-8 shadow-sm space-y-6"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 pb-4 border-b border-line">
            <div>
              <h2 className="heading-5 text-inkPrimary">
                {isConfigError
                  ? 'Configuration unavailable'
                  : isAwsMode
                  ? 'Cognito token sign in'
                  : 'Local role selection'}
              </h2>
              <p className="caption-2 text-inkMuted">
                {isConfigError
                  ? 'Resolve /config.json deployment before authenticating'
                  : isAwsMode
                  ? 'Provide a valid non-expired Cognito JWT (FinOps or Viewer group)'
                  : 'Choose a demo role for the local HTTP server (not a password check)'}
              </p>
            </div>
            <Link to="/" className="caption-3 text-cobalt hover:underline">
              &larr; Back to landing
            </Link>
          </div>

          {isConfigError && (
            <div role="alert" className="rounded-xl bg-critBg border border-critBorder p-4 caption-2 text-critText">
              {configError}
            </div>
          )}

          {auth.signedIn && !isConfigError && (
            <div className="rounded-xl bg-calmBg border border-calmBorder p-4 flex flex-wrap items-center justify-between gap-3">
              <div className="caption-2 text-calmText font-mono">
                Active session: {auth.email || 'user'} ({auth.role})
              </div>
              <div className="flex items-center gap-2">
                <Link to="/admin" className="btn-primary button-xsm">Open console</Link>
                <button type="button" onClick={logout} className="btn-secondary button-xsm">Sign out</button>
              </div>
            </div>
          )}

          {!isConfigError && (
            <form onSubmit={handleSubmit} noValidate className="space-y-4">
              {isAwsMode || !isLocalDemoEnabled ? (
                <div className="space-y-3">
                  <div>
                    <label htmlFor="login-email" className="block caption-3 text-inkPrimary mb-1.5">Email</label>
                    <input
                      id="login-email"
                      type="email"
                      autoComplete="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="user@campuslab.edu"
                      className="w-full rounded-xl bg-subtle border border-lineStrong px-3.5 py-2.5 body-6 text-inkPrimary placeholder:text-inkMuted focus-visible:outline-2 focus-visible:outline-cobalt"
                    />
                  </div>
                  <div>
                    <label htmlFor="login-password" className="block caption-3 text-inkPrimary mb-1.5">Password</label>
                    <input
                      id="login-password"
                      type="password"
                      autoComplete="current-password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Enter password"
                      className="w-full rounded-xl bg-subtle border border-lineStrong px-3.5 py-2.5 body-6 text-inkPrimary placeholder:text-inkMuted focus-visible:outline-2 focus-visible:outline-cobalt"
                    />
                  </div>
                  <div>
                    <label htmlFor="login-jwt" className="block caption-3 text-inkPrimary mb-1.5">Cognito ID / Access JWT</label>
                    <input
                      id="login-jwt"
                      type="password"
                      value={jwtToken}
                      onChange={(e) => setJwtToken(e.target.value)}
                      placeholder="Paste JWT (eyJ...)"
                      className="w-full rounded-xl bg-subtle border border-lineStrong px-3.5 py-2.5 body-6 font-mono text-inkPrimary placeholder:text-inkMuted focus-visible:outline-2 focus-visible:outline-cobalt"
                    />
                  </div>
                </div>
              ) : (
                <>
                  <div>
                    <label htmlFor="login-email" className="block caption-3 text-inkPrimary mb-1.5">Display email (local session label)</label>
                    <input
                      id="login-email"
                      type="email"
                      autoComplete="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="viewer@campuslab.edu"
                      className="w-full rounded-xl bg-subtle border border-lineStrong px-3.5 py-2.5 body-6 text-inkPrimary placeholder:text-inkMuted focus-visible:outline-2 focus-visible:outline-cobalt"
                    />
                  </div>

                  <div className="space-y-1.5">
                    <span className="block caption-3 text-inkPrimary">Select local backend role token</span>
                    <div className="grid grid-cols-2 gap-3">
                      {[
                        { id: 'Viewer', title: 'Viewer', hint: 'Read-only (writes return 403)' },
                        { id: 'FinOps', title: 'FinOps Lead', hint: 'Read & write access' },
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
                            <div className="caption-5 font-mono text-inkMuted">{opt.hint}</div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </>
              )}

              {error && (
                <p role="status" aria-live="polite" className="caption-4 text-critText">
                  {error}
                </p>
              )}

              <button type="submit" className="w-full btn-primary button-md inline-flex items-center justify-center gap-2">
                <span>{isAwsMode ? 'Use Cognito Token' : 'Start Local Session'}</span>
                <span aria-hidden="true">&rarr;</span>
              </button>
            </form>
          )}

          {isLocalDemoEnabled && !isAwsMode && !isConfigError && (
            <div className="rounded-2xl bg-inset border border-line p-4 space-y-3">
              <div className="flex items-center justify-between">
                <span className="caption-3 font-mono text-navyDeep">Quick local role switch</span>
                <span className="caption-5 text-inkMuted">Uses backend demo bearer tokens</span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => handleQuickDemo('viewer@campuslab.edu', 'Viewer')}
                  className="btn-secondary button-sm w-full"
                >
                  Continue as Viewer
                </button>
                <button
                  type="button"
                  onClick={() => handleQuickDemo('finops.lead@campuslab.edu', 'FinOps')}
                  className="btn-secondary button-sm w-full"
                >
                  Continue as FinOps Lead
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

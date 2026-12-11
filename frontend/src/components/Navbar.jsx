import { useEffect, useState } from 'react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

const APP_NAV_ITEMS = [
  { to: '/', label: 'Overview', delay: '0ms' },
  { to: '/architecture', label: 'Architecture', delay: '60ms' },
  { to: '/simulator', label: 'Live simulator', delay: '120ms' },
  { to: '/admin', label: 'Admin console', delay: '180ms' },
  { to: '/docs', label: 'Docs and FAQ', delay: '240ms' },
];

export default function Navbar() {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();
  const { auth, logout } = useAuth();

  useEffect(() => {
    setDrawerOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    document.body.style.overflow = drawerOpen ? 'hidden' : '';
    return () => {
      document.body.style.overflow = '';
    };
  }, [drawerOpen]);

  function handleSignOut() {
    logout();
    setDrawerOpen(false);
    navigate('/');
  }

  return (
    <>
      <header className="fixed top-4 left-0 right-0 z-40 px-4 flex justify-center pointer-events-none">
        <nav
          aria-label="Primary navigation"
          className="pointer-events-auto inline-flex items-center gap-3 sm:gap-4 border border-line rounded-2xl p-2 shadow-sm"
          style={{
            backgroundColor: 'rgba(255, 255, 255, 0.84)',
            backdropFilter: 'blur(16px)',
            WebkitBackdropFilter: 'blur(16px)',
          }}
        >
          <Link
            to="/"
            className="inline-flex items-center gap-2 px-2 py-1 rounded-lg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cobalt"
          >
            <span
              className="w-8 h-8 rounded-lg bg-navyMid inline-flex items-center justify-center shrink-0"
              aria-hidden="true"
            >
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none">
                <path
                  d="M7 17h10.5a3.5 3.5 0 0 0 .5-6.96A4.75 4.75 0 0 0 8.8 8.7 3.8 3.8 0 0 0 7 17Z"
                  stroke="#FFFFFF"
                  strokeWidth="1.6"
                  strokeLinejoin="round"
                />
                <circle cx="12.2" cy="12.6" r="1.9" fill="#93C5FD" />
              </svg>
            </span>
            <span className="title-4 text-inkPrimary whitespace-nowrap">Cost Watch</span>
          </Link>

          {auth.signedIn && (
            <ul className="hidden lg:flex items-center gap-1">
              {APP_NAV_ITEMS.map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.to === '/'}
                    className={({ isActive }) =>
                      `title-4 px-3 py-2 rounded-lg transition-colors duration-300 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cobalt ${
                        isActive ? 'bg-inset text-inkPrimary' : 'text-inkSecondary hover:text-inkPrimary'
                      }`
                    }
                  >
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          )}

          <div className="flex items-center gap-2">
            {auth.signedIn ? (
              <>
                <span className="hidden sm:inline-flex items-center px-2.5 py-1 rounded-lg bg-inset border border-line caption-4 font-mono text-navyDeep">
                  {auth.role}
                </span>
                <button
                  type="button"
                  onClick={handleSignOut}
                  className="hidden sm:inline-flex items-center btn-secondary button-sm whitespace-nowrap"
                >
                  Sign out
                </button>
              </>
            ) : (
              <Link to="/login" className="inline-flex items-center btn-primary button-sm whitespace-nowrap">
                Sign in
              </Link>
            )}

            {auth.signedIn && (
              <button
                type="button"
                onClick={() => setDrawerOpen((prev) => !prev)}
                aria-label={drawerOpen ? 'Close navigation menu' : 'Open navigation menu'}
                aria-expanded={drawerOpen}
                aria-controls="mobile-drawer"
                className={`lg:hidden w-10 h-10 rounded-lg bg-inset border border-line inline-flex flex-col items-center justify-center gap-1.5 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cobalt active:scale-95 transition-transform duration-300 ${
                  drawerOpen ? 'menu-open' : ''
                }`}
              >
                <span className="burger-line burger-top block w-5 h-0.5 bg-navyDeep rounded-full" />
                <span className="burger-line burger-bot block w-5 h-0.5 bg-navyDeep rounded-full" />
              </button>
            )}
          </div>
        </nav>
      </header>

      {auth.signedIn && (
        <div
          id="mobile-drawer"
          className={`mobile-drawer fixed inset-0 z-30 bg-ground/95 backdrop-blur-xl pt-24 px-6 pb-8 flex flex-col justify-between lg:hidden ${
            drawerOpen ? 'is-open' : ''
          }`}
        >
          <nav aria-label="Mobile navigation" className="flex flex-col gap-6">
            {APP_NAV_ITEMS.map((item) => (
              <Link
                key={item.to}
                to={item.to}
                className="drawer-link heading-4 text-inkPrimary"
                style={{ transitionDelay: item.delay }}
                onClick={() => setDrawerOpen(false)}
              >
                {item.label}
              </Link>
            ))}
          </nav>
          <div className="drawer-link space-y-2" style={{ transitionDelay: '300ms' }}>
            <button
              type="button"
              onClick={handleSignOut}
              className="w-full inline-flex items-center justify-center btn-secondary button-md"
            >
              Sign out ({auth.role})
            </button>
          </div>
        </div>
      )}
    </>
  );
}

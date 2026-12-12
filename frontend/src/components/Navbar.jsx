import { useEffect, useState } from 'react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

const APP_NAV_ITEMS = [
  { to: '/', label: 'Overview', delay: '0ms' },
  { to: '/admin', label: 'Budgets', delay: '40ms' },
  { to: '/alerts', label: 'Alerts', delay: '80ms' },
  { to: '/finops', label: 'FinOps', delay: '120ms' },
  { to: '/intelligence', label: 'Intelligence', delay: '160ms' },
  { to: '/architecture', label: 'Architecture', delay: '200ms' },
  { to: '/docs', label: 'Docs', delay: '240ms' },
];

const LANDING_SECTIONS = [
  { id: 'problem', label: 'The problem', delay: '0ms' },
  { id: 'how-it-works', label: 'How it works', delay: '60ms' },
  { id: 'explore', label: 'Platform', delay: '120ms' },
  { id: 'cost-estimate', label: 'Cost estimate', delay: '180ms' },
];

export default function Navbar() {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [activeSection, setActiveSection] = useState('');
  const location = useLocation();
  const navigate = useNavigate();
  const { auth, logout } = useAuth();

  useEffect(() => {
    setDrawerOpen(false);
  }, [location.pathname, location.hash]);

  useEffect(() => {
    if (auth.signedIn || location.pathname !== '/') {
      setActiveSection('');
      return undefined;
    }

    function updateActiveSection() {
      const scrollMarker = window.scrollY + 180;
      let current = '';
      for (const sec of LANDING_SECTIONS) {
        const el = document.getElementById(sec.id);
        if (el && scrollMarker >= el.offsetTop) {
          current = sec.id;
        }
      }
      setActiveSection(current);
    }

    updateActiveSection();
    window.addEventListener('scroll', updateActiveSection, { passive: true });
    return () => window.removeEventListener('scroll', updateActiveSection);
  }, [auth.signedIn, location.pathname]);

  useEffect(() => {
    document.body.style.overflow = drawerOpen ? 'hidden' : '';
    return () => {
      document.body.style.overflow = '';
    };
  }, [drawerOpen]);

  function handleSectionClick(e, id) {
    e.preventDefault();
    setDrawerOpen(false);
    setActiveSection(id);
    if (location.pathname === '/') {
      const target = document.getElementById(id);
      if (target) {
        target.scrollIntoView({ behavior: 'smooth' });
      }
      window.history.replaceState(null, '', `/#${id}`);
    } else {
      navigate(`/#${id}`);
    }
  }

  function handleSignOut() {
    logout();
    setDrawerOpen(false);
    navigate('/');
  }

  return (
    <>
      <header className="fixed top-4 left-0 right-0 z-40 px-4 sm:px-6 flex justify-center pointer-events-none">
        <nav
          aria-label="Primary navigation"
          className={`pointer-events-auto w-full max-w-6xl flex items-center justify-between ${
            auth.signedIn ? 'lg:grid lg:grid-cols-[1fr_auto_1fr]' : 'md:grid md:grid-cols-[1fr_auto_1fr]'
          } gap-3 sm:gap-4 border border-line/90 rounded-2xl px-3 sm:px-4 py-2 shadow-[0_10px_30px_-14px_rgba(11,34,89,0.16)] transition-all duration-300`}
          style={{
            backgroundColor: 'rgba(255, 255, 255, 0.88)',
            backdropFilter: 'blur(16px)',
            WebkitBackdropFilter: 'blur(16px)',
          }}
        >
          <Link
            to="/"
            className="justify-self-start inline-flex items-center gap-2.5 px-1.5 py-1 rounded-xl focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cobalt"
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
            <span className="title-3 font-semibold text-inkPrimary whitespace-nowrap">CloudWard</span>
            {!auth.signedIn && (
              <span className="hidden xl:inline-flex items-center pl-2.5 ml-0.5 border-l border-line caption-4 text-inkMuted whitespace-nowrap">
                AWS FinOps Monitor
              </span>
            )}
          </Link>

          {auth.signedIn ? (
            <ul className="hidden lg:inline-flex justify-self-center items-center gap-1 p-1 rounded-xl bg-inset/75 border border-line/80">
              {APP_NAV_ITEMS.map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.to === '/'}
                    className={({ isActive }) =>
                      `inline-flex items-center justify-center px-2.5 xl:px-3 py-1.5 rounded-lg text-[13px] font-medium leading-none transition-all duration-300 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cobalt whitespace-nowrap border ${
                        isActive
                          ? 'bg-card text-navyDeep border-line/80 shadow-sm'
                          : 'border-transparent text-inkSecondary hover:text-navyDeep hover:bg-card/60'
                      }`
                    }
                  >
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          ) : (
            <ul className="hidden md:inline-flex justify-self-center items-center gap-1 p-1 rounded-xl bg-inset/75 border border-line/80">
              {LANDING_SECTIONS.map((sec) => {
                const isActive = location.pathname === '/' && activeSection === sec.id;
                return (
                  <li key={sec.id}>
                    <a
                      href={`/#${sec.id}`}
                      onClick={(e) => handleSectionClick(e, sec.id)}
                      className={`inline-flex items-center justify-center px-3.5 py-1.5 rounded-lg text-[13px] font-medium leading-none transition-all duration-300 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cobalt whitespace-nowrap border ${
                        isActive
                          ? 'bg-card text-navyDeep border-line/80 shadow-sm'
                          : 'border-transparent text-inkSecondary hover:text-navyDeep hover:bg-card/60'
                      }`}
                    >
                      {sec.label}
                    </a>
                  </li>
                );
              })}
            </ul>
          )}

          <div className="justify-self-end flex items-center gap-2 shrink-0">
            {auth.signedIn ? (
              <>
                <span className="hidden sm:inline-flex items-center px-2.5 py-1.5 rounded-xl bg-inset border border-line caption-4 font-mono text-navyDeep">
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
              <Link
                to="/login"
                className="inline-flex items-center gap-1.5 btn-primary button-sm whitespace-nowrap"
              >
                <span>Sign in</span>
                <span aria-hidden="true">&rarr;</span>
              </Link>
            )}

            <button
              type="button"
              onClick={() => setDrawerOpen((prev) => !prev)}
              aria-label={drawerOpen ? 'Close navigation menu' : 'Open navigation menu'}
              aria-expanded={drawerOpen}
              aria-controls="mobile-drawer"
              className={`lg:hidden ${!auth.signedIn ? 'md:hidden' : ''} w-10 h-10 rounded-xl bg-inset border border-line inline-flex flex-col items-center justify-center gap-1.5 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cobalt active:scale-95 transition-transform duration-300 ${
                drawerOpen ? 'menu-open' : ''
              }`}
            >
              <span className="burger-line burger-top block w-5 h-0.5 bg-navyDeep rounded-full" />
              <span className="burger-line burger-bot block w-5 h-0.5 bg-navyDeep rounded-full" />
            </button>
          </div>
        </nav>
      </header>

      <div
        id="mobile-drawer"
        className={`mobile-drawer fixed inset-0 z-30 bg-ground/95 backdrop-blur-xl pt-24 px-6 pb-8 flex flex-col justify-between ${
          auth.signedIn ? 'lg:hidden' : 'md:hidden'
        } ${drawerOpen ? 'is-open' : ''}`}
      >
        <nav aria-label="Mobile navigation" className="flex flex-col gap-6">
          {auth.signedIn
            ? APP_NAV_ITEMS.map((item) => (
                <Link
                  key={item.to}
                  to={item.to}
                  className="drawer-link heading-4 text-inkPrimary"
                  style={{ transitionDelay: item.delay }}
                  onClick={() => setDrawerOpen(false)}
                >
                  {item.label}
                </Link>
              ))
            : LANDING_SECTIONS.map((sec) => (
                <a
                  key={sec.id}
                  href={`/#${sec.id}`}
                  className="drawer-link heading-4 text-inkPrimary"
                  style={{ transitionDelay: sec.delay }}
                  onClick={(e) => handleSectionClick(e, sec.id)}
                >
                  {sec.label}
                </a>
              ))}
        </nav>
        <div className="drawer-link space-y-2" style={{ transitionDelay: '300ms' }}>
          {auth.signedIn ? (
            <button
              type="button"
              onClick={handleSignOut}
              className="w-full inline-flex items-center justify-center btn-secondary button-md"
            >
              Sign out ({auth.role})
            </button>
          ) : (
            <Link
              to="/login"
              onClick={() => setDrawerOpen(false)}
              className="w-full inline-flex items-center justify-center btn-primary button-md"
            >
              Sign in to CloudWard
            </Link>
          )}
        </div>
      </div>
    </>
  );
}

import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import OrbitalVortexCanvas from '../components/OrbitalVortexCanvas';
import { useAuth } from '../context/AuthContext';
import { cardMotionProps } from '../utils/cardMotion';

const PROBLEM_DATA = {
  day18: {
    note: 'Day 18: lab_ml escalated to CRIT on $687 forecast. One alert sent to Priya Nair.',
    rows: [
      { name: 'lab_ml', owner: 'priya.nair@lab.edu', spend: '$412 / $500', pct: 0.824, badge: 'CRIT · Alert sent', badgeClass: 'bg-critBg border-critBorder text-critText', barColor: '#991B1B' },
      { name: 'robotics_club', owner: 'arjun.mehta@lab.edu', spend: '$268 / $400', pct: 0.67, badge: 'WATCH', badgeClass: 'bg-warnBg border-warnBorder text-warnText', barColor: '#B45309' },
      { name: 'nlp_team', owner: 'sara.lin@lab.edu', spend: '$194 / $600', pct: 0.323, badge: 'OK', badgeClass: 'bg-inset border-line text-navyMid', barColor: '#1D4ED8' },
      { name: 'unassigned', owner: 'finops@lab.edu', spend: '$86', pct: 0.18, badge: 'FinOps review', badgeClass: 'bg-inset border-line text-inkSecondary', barColor: '#5B708E' },
    ],
  },
  day19: {
    note: 'Day 19: lab_ml fingerprint unchanged (CRIT | EC2). DynamoDB conditional write suppressed repeat email.',
    rows: [
      { name: 'lab_ml', owner: 'priya.nair@lab.edu', spend: '$435 / $500', pct: 0.87, badge: 'CRIT · Deduplicated', badgeClass: 'bg-inset border-lineStrong text-navyMid', barColor: '#0B2259' },
      { name: 'robotics_club', owner: 'arjun.mehta@lab.edu', spend: '$279 / $400', pct: 0.697, badge: 'WATCH · Deduplicated', badgeClass: 'bg-inset border-line text-inkSecondary', barColor: '#B45309' },
      { name: 'nlp_team', owner: 'sara.lin@lab.edu', spend: '$206 / $600', pct: 0.343, badge: 'OK', badgeClass: 'bg-inset border-line text-navyMid', barColor: '#1D4ED8' },
      { name: 'unassigned', owner: 'finops@lab.edu', spend: '$91', pct: 0.19, badge: 'FinOps review', badgeClass: 'bg-inset border-line text-inkSecondary', barColor: '#5B708E' },
    ],
  },
};

const TAGLINE_WORDS =
  'One shared AWS bill hides every runaway cluster. Cost Watch names the project, ranks the driver, and alerts the owner once.'.split(' ');

const HOW_IT_WORKS_BAND = [
  {
    step: '01',
    title: 'Daily Parquet Billing Query',
    tag: 'S3 CUR + Athena',
    desc: 'Reads daily Cost and Usage Report Parquet files and groups spend by user:Project and AWS service, isolating untagged resources into unassigned.',
  },
  {
    step: '02',
    title: 'Forecast & Tier Escalation',
    tag: '50% · 80% · 100%',
    desc: 'Maps utilization to WATCH, WARN, and CRIT, then extrapolates month end run rate and escalates early whenever forecast hits 100% or more.',
  },
  {
    step: '03',
    title: 'One Alert via SHA 256',
    tag: 'DynamoDB + SES/SNS',
    desc: 'Hashes project, period, tier, and top cost driver into DynamoDB with a conditional write so owners receive one clear alert with zero spam.',
  },
];

export default function OverviewPage() {
  const { auth } = useAuth();
  const [pulseCount, setPulseCount] = useState(0);
  const [probMode, setProbMode] = useState('day18');
  const [activeWords, setActiveWords] = useState(TAGLINE_WORDS.length);
  const [email, setEmail] = useState('');
  const [projects, setProjects] = useState('');
  const [feedback, setFeedback] = useState({ text: '', isError: false });
  const taglineRef = useRef(null);

  useEffect(() => {
    const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const els = document.querySelectorAll('.reveal-section');
    if (prefersReducedMotion) {
      els.forEach((el) => el.classList.add('is-visible'));
      return undefined;
    }
    const obs = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-visible');
            obs.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.08 }
    );
    els.forEach((el) => obs.observe(el));
    return () => obs.disconnect();
  }, []);

  useEffect(() => {
    const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (prefersReducedMotion) {
      setActiveWords(TAGLINE_WORDS.length);
      return undefined;
    }
    let ticking = false;
    function update() {
      ticking = false;
      const el = taglineRef.current;
      if (!el) return;
      const rect = el.getBoundingClientRect();
      const vh = window.innerHeight || 800;
      const start = vh * 0.88;
      const end = vh * 0.34;
      const progress = Math.min(1, Math.max(0, (start - rect.top) / (start - end)));
      setActiveWords(Math.floor(progress * (TAGLINE_WORDS.length + 1)));
    }
    function onScroll() {
      if (!ticking) {
        ticking = true;
        requestAnimationFrame(update);
      }
    }
    window.addEventListener('scroll', onScroll, { passive: true });
    update();
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  function handleChecklistSubmit(e) {
    e.preventDefault();
    const trimmed = email.trim();
    if (!trimmed || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)) {
      setFeedback({ text: 'Enter a valid work email address to continue.', isError: true });
      return;
    }
    if (!projects) {
      setFeedback({ text: 'Select your approximate AWS project count.', isError: true });
      return;
    }
    setFeedback({ text: `Deployment checklist sent to ${trimmed}.`, isError: false });
    setEmail('');
    setProjects('');
  }

  const prob = PROBLEM_DATA[probMode];

  return (
    <div>
      {/* HERO SECTION */}
      <section className="relative pt-32 pb-20 px-4 sm:px-6 overflow-hidden bg-ground">
        <OrbitalVortexCanvas pulseCount={pulseCount} />

        <div className="relative z-10 max-w-6xl mx-auto">
          <div className="max-w-6xl mx-auto text-center flex flex-col items-center gap-6">
            <h1 className="hero-display-navy">
              Daily AWS spend clarity
              <br />
              without month end surprises
            </h1>

            <p className="body-3 text-inkSecondary max-w-[680px] bg-ground/80 backdrop-blur-sm rounded-xl px-4 py-2">
              Shared cloud accounts get one bill, and nobody sees which project is overspending until the month ends. Cost Watch checks spend per project every day, forecasts month end totals, and sends the owner one clear alert naming the exact cost driver.
            </p>

            <div className="flex flex-col items-center gap-3 pt-2">
              <Link to={auth.signedIn ? '/simulator' : '/login'} className="inline-flex items-center gap-2 btn-primary button-md">
                <span>{auth.signedIn ? 'Open live simulator' : 'Sign in to explore'}</span>
                <svg width="18" height="18" viewBox="0 0 256 256" fill="none" stroke="currentColor" strokeWidth="20" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <line x1="40" y1="128" x2="216" y2="128" />
                  <polyline points="144 56 216 128 144 200" />
                </svg>
              </Link>
              <p className="caption-2 text-inkMuted bg-ground/80 backdrop-blur-sm px-3 py-1 rounded-lg">
                Built for shared AWS accounts · About $1 to $3 per month for 50 projects
              </p>
            </div>
          </div>

          {/* Floating White lab_ml Live Alert Preview Card */}
          <div
            {...cardMotionProps}
            className="cloud-hover-card mt-12 max-w-4xl mx-auto bg-card/95 backdrop-blur-md border border-line rounded-3xl p-4 sm:p-6 shadow-sm space-y-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-inset border border-line caption-3 font-mono text-navyDeep">
                  <svg width="14" height="14" viewBox="0 0 256 256" fill="none" stroke="#1D4ED8" strokeWidth="20" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M42.34 138.34A8 8 0 0 1 40 132.69V40h92.69a8 8 0 0 1 5.65 2.34l99.32 99.32a8 8 0 0 1 0 11.31L153 237.66a8 8 0 0 1-11.31 0Z" />
                    <circle cx="84" cy="84" r="12" fill="#1D4ED8" stroke="none" />
                  </svg>
                  <span>user:Project = lab_ml</span>
                </span>
                <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-critBg border border-critBorder caption-3 font-mono text-critText">
                  <span className="w-2 h-2 rounded-full bg-critText" />
                  <span>CRIT forecast escalation</span>
                </span>
              </div>

              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-calmBg border border-calmBorder caption-4 font-mono text-calmText">
                <svg width="14" height="14" viewBox="0 0 256 256" fill="none" stroke="currentColor" strokeWidth="20" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M40 114.72V56a8 8 0 0 1 8-8h160a8 8 0 0 1 8 8v58.72c0 84-71.3 111.78-85.54 116.51a7.54 7.54 0 0 1-4.92 0C111.3 226.5 40 198.72 40 114.72Z" />
                  <polyline points="88 136 112 160 168 104" />
                </svg>
                <span>SHA 256 dedup active</span>
              </span>
            </div>

            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 font-mono">
              <div className="rounded-lg bg-inset border border-line p-3 space-y-1">
                <div className="caption-5 text-inkMuted">Monthly budget</div>
                <div className="heading-5 text-navyDeep">$500</div>
                <div className="caption-5 text-inkSecondary">Rule in DynamoDB</div>
              </div>
              <div className="rounded-lg bg-inset border border-line p-3 space-y-1">
                <div className="caption-5 text-inkMuted">Day 18 spend</div>
                <div className="heading-5 text-warnText">$412</div>
                <div className="caption-5 text-warnText">82% WARN tier</div>
              </div>
              <div className="rounded-lg bg-inset border border-line p-3 space-y-1">
                <div className="caption-5 text-inkMuted">Month end forecast</div>
                <div className="heading-5 text-critText">$687</div>
                <div className="caption-5 text-critText">137% CRIT tier</div>
              </div>
              <div className="rounded-lg bg-inset border border-line p-3 space-y-1">
                <div className="caption-5 text-inkMuted">Top cost driver</div>
                <div className="heading-5 text-navyBright">EC2 $236</div>
                <div className="caption-5 text-inkSecondary">RDS $98 · S3 $41</div>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
              <div className="inline-flex items-center gap-2 caption-2 text-inkSecondary">
                <svg width="16" height="16" viewBox="0 0 256 256" fill="none" stroke="#1D4ED8" strokeWidth="20" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <rect x="32" y="56" width="192" height="144" rx="8" />
                  <polyline points="224 56 128 144 32 56" />
                </svg>
                <span>Alert routed once to <span className="font-mono text-navyDeep">priya.nair@lab.edu</span></span>
              </div>

              <button
                type="button"
                onClick={() => setPulseCount((c) => c + 1)}
                className="btn-secondary button-sm inline-flex items-center gap-2"
              >
                <svg width="16" height="16" viewBox="0 0 256 256" fill="none" stroke="#1D4ED8" strokeWidth="20" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M40 128c24-24 48-24 72 0s48 24 72 0 32-24 32-24" />
                  <path d="M40 176c24-24 48-24 72 0s48 24 72 0 32-24 32-24" />
                  <path d="M40 80c24-24 48-24 72 0s48 24 72 0 32-24 32-24" />
                </svg>
                <span>Pulse wave</span>
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* PROBLEM VS SOLUTION SECTION */}
      <section id="problem" className="py-20 px-4 sm:px-6 reveal-section scroll-mt-24">
        <div className="max-w-6xl mx-auto space-y-12">
          <div className="max-w-[680px] space-y-3">
            <div className="caption-3 text-cobalt uppercase tracking-wider">The problem</div>
            <h2 className="heading-3 text-inkPrimary">Shared AWS accounts hide spend until the invoice is final</h2>
            <p className="body-3 text-inkSecondary">
              Engineering teams, research labs, and student clubs share one AWS account. Bills are reviewed after money is spent, and native AWS Budgets lacks per project owners, ranked cost drivers, and alert deduplication.
            </p>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-stretch">
            <article
              {...cardMotionProps}
              className="cloud-hover-card bg-card border border-line rounded-2xl p-4 sm:p-6 flex flex-col justify-between gap-6"
            >
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-2 title-3 text-inkPrimary">
                    <span>Without Cost Watch: one opaque invoice</span>
                  </span>
                  <span className="px-2.5 py-1 rounded-lg bg-critBg border border-critBorder caption-4 font-mono text-critText">
                    Month end surprise
                  </span>
                </div>

                <div className="rounded-lg bg-inset border border-line p-4 space-y-3 font-mono">
                  <div className="flex items-baseline justify-between pb-3 border-b border-line">
                    <span className="caption-4 text-inkSecondary">Shared AWS Account Total</span>
                    <span className="heading-5 text-navyDeep">$4,280.14</span>
                  </div>
                  <div className="space-y-2 caption-4">
                    {[
                      ['EC2 Compute', '$2,410.50'],
                      ['RDS Databases', '$984.20'],
                      ['S3 Storage', '$412.84'],
                      ['Other Services', '$472.60'],
                    ].map(([svc, amt]) => (
                      <div key={svc} className="flex items-center justify-between rounded-lg bg-card border border-line px-3 py-2">
                        <span className="text-inkPrimary">{svc}</span>
                        <span className="text-inkMuted">Owner unknown</span>
                        <span className="text-navyDeep">{amt}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              <ul className="space-y-2 body-6 text-inkSecondary">
                <li>Teams share one AWS account so the bill never shows who spent what.</li>
                <li>Overruns are discovered weeks later after budgets are already exhausted.</li>
              </ul>
            </article>

            <article
              {...cardMotionProps}
              className="cloud-hover-card bg-card border border-lineStrong rounded-2xl p-4 sm:p-6 flex flex-col justify-between gap-6"
            >
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-2 title-3 text-inkPrimary">
                    <span>With Cost Watch: daily per project attribution</span>
                  </span>

                  <div role="tablist" aria-label="Daily attribution check mode" className="inline-flex items-center gap-1 bg-inset border border-line rounded-lg p-1">
                    <button
                      type="button"
                      role="tab"
                      aria-selected={probMode === 'day18'}
                      onClick={() => setProbMode('day18')}
                      className={`px-2.5 py-1 rounded caption-4 font-mono transition-colors duration-300 ${
                        probMode === 'day18' ? 'bg-navyMid text-white' : 'text-inkSecondary hover:text-inkPrimary'
                      }`}
                    >
                      Day 18 first breach
                    </button>
                    <button
                      type="button"
                      role="tab"
                      aria-selected={probMode === 'day19'}
                      onClick={() => setProbMode('day19')}
                      className={`px-2.5 py-1 rounded caption-4 font-mono transition-colors duration-300 ${
                        probMode === 'day19' ? 'bg-navyMid text-white' : 'text-inkSecondary hover:text-inkPrimary'
                      }`}
                    >
                      Day 19 duplicate suppressed
                    </button>
                  </div>
                </div>

                <div className="space-y-3">
                  {prob.rows.map((r) => (
                    <div key={r.name} className="rounded-lg bg-inset border border-line p-3 space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2 font-mono caption-4">
                        <div className="flex items-center gap-2">
                          <span className="text-navyDeep font-semibold">{r.name}</span>
                          <span className="caption-5 text-inkMuted">{r.owner}</span>
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="text-navyDeep">{r.spend}</span>
                          <span className={`px-2 py-0.5 rounded border caption-5 ${r.badgeClass}`}>{r.badge}</span>
                        </div>
                      </div>
                      <div className="h-1.5 w-full rounded-full bg-card overflow-hidden">
                        <div className="h-full bar-fill" style={{ backgroundColor: r.barColor, transform: `scaleX(${r.pct})` }} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded-lg bg-inset border border-line p-3 caption-2 text-inkSecondary">
                {prob.note}
              </div>
            </article>
          </div>
        </div>
      </section>

      {/* WORD BY WORD SCROLL TAGLINE REVEAL */}
      <section className="relative py-24 px-4 sm:px-6 overflow-hidden">
        <div className="absolute inset-0 pointer-events-none flex items-center justify-center opacity-10" aria-hidden="true">
          <svg width="960" height="320" viewBox="0 0 960 320" fill="none" className="max-w-full h-auto">
            <ellipse cx="480" cy="160" rx="440" ry="120" stroke="#051336" strokeWidth="1.25" />
            <ellipse cx="480" cy="160" rx="350" ry="92" stroke="#0B2259" strokeWidth="1.25" />
            <ellipse cx="480" cy="160" rx="260" ry="64" stroke="#1D4ED8" strokeWidth="1.25" />
          </svg>
        </div>
        <div className="relative z-10 max-w-6xl mx-auto">
          <div className="max-w-[680px] mx-auto text-center">
            <p ref={taglineRef} className="heading-2 text-navyDeep">
              {TAGLINE_WORDS.map((word, idx) => (
                <span key={idx} className={`reveal-word mr-2 ${idx < activeWords ? 'is-active' : ''}`}>
                  {word}
                </span>
              ))}
            </p>
          </div>
        </div>
      </section>

      {/* HOW IT WORKS OVERVIEW BAND */}
      <section id="how-it-works" className="py-20 px-4 sm:px-6 reveal-section scroll-mt-24">
        <div className="max-w-6xl mx-auto space-y-10">
          <div className="max-w-[680px] space-y-3">
            <div className="caption-3 text-cobalt uppercase tracking-wider">How Cost Watch works</div>
            <h2 className="heading-3 text-inkPrimary">Three automated stages from billing export to owner alert</h2>
            <p className="body-3 text-inkSecondary">
              Built as a lightweight serverless pipeline that runs every morning across your shared AWS account without idle servers or noisy repeat emails.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            {HOW_IT_WORKS_BAND.map((item) => (
              <article
                key={item.step}
                {...cardMotionProps}
                className="cloud-hover-card bg-card border border-line rounded-2xl p-6 space-y-3"
              >
                <div className="flex items-center justify-between">
                  <span className="px-2.5 py-1 rounded-lg bg-inset border border-line caption-3 font-mono text-navyMid">
                    Stage {item.step}
                  </span>
                  <span className="caption-5 font-mono text-cobalt">{item.tag}</span>
                </div>
                <h3 className="title-2 text-inkPrimary">{item.title}</h3>
                <p className="body-6 text-inkSecondary">{item.desc}</p>
              </article>
            ))}
          </div>
        </div>
      </section>

      {/* EXPLORE PLATFORM DIRECTORY */}
      <section id="explore" className="py-20 px-4 sm:px-6 reveal-section scroll-mt-24">
        <div className="max-w-6xl mx-auto space-y-8">
          <div className="max-w-[680px] space-y-3">
            <div className="caption-3 text-cobalt uppercase tracking-wider">Explore the platform</div>
            <h2 className="heading-3 text-inkPrimary">Inspect every layer of Cloud Resource Cost Watch</h2>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
            {[
              { to: '/architecture', title: 'Architecture', desc: 'Explore all 9 serverless AWS steps, engineering pillars, and monthly cost breakdown.', cta: 'View pipeline' },
              { to: '/simulator', title: 'Live simulator', desc: 'Replay the lab_ml breach story, compute real SHA 256 fingerprints, and test deduplication.', cta: 'Launch workbench' },
              { to: '/admin', title: 'Admin console', desc: 'Manage DynamoDB project budgets, thresholds, and triage untagged AWS spend.', cta: 'Open console' },
              { to: '/docs', title: 'Docs and FAQ', desc: 'Track the interactive deployment checklist and read answers to 8 common questions.', cta: 'Read docs' },
            ].map((card) => (
              <Link
                key={card.to}
                to={auth.signedIn ? card.to : '/login'}
                {...cardMotionProps}
                className="cloud-hover-card group bg-card border border-line rounded-2xl p-6 flex flex-col justify-between gap-4"
              >
                <div className="space-y-3">
                  <h3 className="title-2 text-inkPrimary">{card.title}</h3>
                  <p className="body-6 text-inkSecondary">{card.desc}</p>
                </div>
                <span className="inline-flex items-center gap-1 caption-3 text-cobalt">{auth.signedIn ? card.cta : 'Sign in to open'} →</span>
              </Link>
            ))}
          </div>
        </div>
      </section>

      {/* MONTHLY COST & DEPLOYMENT CHECKLIST */}
      <section id="cost-estimate" className="py-20 px-4 sm:px-6 reveal-section scroll-mt-24">
        <div
          {...cardMotionProps}
          className="cloud-hover-card max-w-5xl mx-auto bg-card border border-lineStrong rounded-3xl p-4 sm:p-6"
        >
          <div className="rounded-2xl bg-inset border border-line p-6 sm:p-10 grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
            <div className="lg:col-span-5 space-y-3">
              <span className="inline-flex items-center gap-2 px-3 py-1 rounded-lg bg-card border border-line caption-3 font-mono text-navyMid">
                <span>Serverless operating cost</span>
              </span>
              <div className="heading-3 font-mono text-navyDeep">$1 to $3 per month</div>
              <p className="body-6 text-inkSecondary">
                Estimated for daily checks across roughly 50 projects using S3 Parquet, Athena, Lambda, DynamoDB, and SES. Confirm exact figures for your region in the AWS Pricing Calculator.
              </p>
            </div>

            <div className="lg:col-span-7 bg-card border border-line rounded-2xl p-6 space-y-4">
              <h3 className="title-2 text-inkPrimary">Get the deployment checklist</h3>
              <form onSubmit={handleChecklistSubmit} noValidate className="space-y-4">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="ov-email" className="block caption-3 text-inkPrimary mb-1">Work email</label>
                    <input
                      id="ov-email"
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="priya.nair@lab.edu"
                      className="w-full rounded-lg bg-subtle border border-lineStrong px-3 py-2 body-6 text-inkPrimary placeholder:text-inkMuted focus-visible:outline-2 focus-visible:outline-cobalt"
                    />
                  </div>
                  <div>
                    <label htmlFor="ov-projects" className="block caption-3 text-inkPrimary mb-1">Shared AWS projects</label>
                    <select
                      id="ov-projects"
                      value={projects}
                      onChange={(e) => setProjects(e.target.value)}
                      className="w-full rounded-lg bg-subtle border border-lineStrong px-3 py-2 body-6 text-inkPrimary focus-visible:outline-2 focus-visible:outline-cobalt"
                    >
                      <option value="">Select project count</option>
                      <option value="1 to 15">1 to 15 projects</option>
                      <option value="16 to 50">16 to 50 projects</option>
                      <option value="51 to 150">51 to 150 projects</option>
                    </select>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-3">
                  <button type="submit" className="btn-primary button-sm">Get the deployment checklist</button>
                  <span className="caption-5 text-inkMuted">Self hosted in your AWS account</span>
                </div>
                <p role="status" aria-live="polite" className={`caption-2 min-h-[20px] ${feedback.isError ? 'text-critText' : 'text-calmText'}`}>
                  {feedback.text}
                </p>
              </form>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}

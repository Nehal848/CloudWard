import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { getAlerts, getAnomalies, getProjects, getRecommendations } from '../api/client';
import OrbitalVortexCanvas from '../components/OrbitalVortexCanvas';
import { ApiErrorBanner } from '../components/StatusFeedback';
import { useAuth } from '../context/AuthContext';
import { cardMotionProps } from '../utils/cardMotion';
import { formatCurrency, formatPct, tierBadgeClass } from '../utils/formatters';

const PROBLEM_DATA = {
  day18: {
    note: 'Sample Day 18 scenario: lab-ml escalated to CRIT (forecast) on $687 projection. One alert sent to Maya Lin.',
    rows: [
      { name: 'lab-ml', owner: 'maya.lin@example.edu', spend: '$412 / $500', pct: 0.824, badge: 'CRIT (forecast) · Alert sent', badgeClass: 'bg-critBg border-critBorder text-critText', barColor: '#991B1B' },
      { name: 'research-hpc', owner: 'priya.nair@example.edu', spend: '$560 / $1000', pct: 0.56, badge: 'WATCH', badgeClass: 'bg-warnBg border-warnBorder text-warnText', barColor: '#B45309' },
      { name: 'club-web', owner: 'devon.patel@example.edu', spend: '$68 / $200', pct: 0.34, badge: 'OK', badgeClass: 'bg-inset border-line text-navyMid', barColor: '#1D4ED8' },
      { name: 'unassigned', owner: 'finops@example.edu', spend: '$48', pct: 0.14, badge: 'FinOps review', badgeClass: 'bg-inset border-line text-inkSecondary', barColor: '#5B708E' },
    ],
  },
  day19: {
    note: 'Sample Day 19 scenario: lab-ml remains at FORECAST_CRIT. State store suppressed repeat email while updating cost driver summaries.',
    rows: [
      { name: 'lab-ml', owner: 'maya.lin@example.edu', spend: '$435 / $500', pct: 0.87, badge: 'CRIT (forecast) · Deduplicated', badgeClass: 'bg-inset border-lineStrong text-navyMid', barColor: '#0B2259' },
      { name: 'research-hpc', owner: 'priya.nair@example.edu', spend: '$592 / $1000', pct: 0.592, badge: 'WATCH · Deduplicated', badgeClass: 'bg-inset border-line text-inkSecondary', barColor: '#B45309' },
      { name: 'club-web', owner: 'devon.patel@example.edu', spend: '$72 / $200', pct: 0.36, badge: 'OK', badgeClass: 'bg-inset border-line text-navyMid', barColor: '#1D4ED8' },
      { name: 'unassigned', owner: 'finops@example.edu', spend: '$51', pct: 0.15, badge: 'FinOps review', badgeClass: 'bg-inset border-line text-inkSecondary', barColor: '#5B708E' },
    ],
  },
};

const TAGLINE_WORDS =
  'One shared AWS bill hides every runaway cluster. CloudWard names the project, ranks the driver, and alerts the owner once.'.split(' ');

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
    title: 'Severity-Gated SHA 256 Lifecycle',
    tag: 'DynamoDB + SES/SNS',
    desc: 'Separates breach identity from notification severity (DETECTED -> PENDING -> SENT) so cost-driver changes update summaries without alert spam.',
  },
];

export default function OverviewPage() {
  const { auth } = useAuth();
  const [pulseCount, setPulseCount] = useState(0);
  const [probMode, setProbMode] = useState('day18');
  const [activeWords, setActiveWords] = useState(TAGLINE_WORDS.length);
  const taglineRef = useRef(null);

  const [liveSummary, setLiveSummary] = useState(null);
  const [liveLoading, setLiveLoading] = useState(false);
  const [liveError, setLiveError] = useState(null);
  const summarySeqRef = useRef(0);

  const loadLiveSummary = useCallback(async (signal) => {
    if (!auth.signedIn || !auth.token) {
      setLiveSummary(null);
      setLiveError(null);
      return;
    }
    const seq = ++summarySeqRef.current;
    setLiveLoading(true);
    const [projRes, alertRes, anomRes, recRes] = await Promise.allSettled([
      getProjects(auth.token, { signal }),
      getAlerts(auth.token, { signal }),
      getAnomalies(auth.token, { signal }),
      getRecommendations(auth.token, { signal }),
    ]);
    if (seq !== summarySeqRef.current || signal?.aborted) return;

    const projOk = projRes.status === 'fulfilled' ? projRes.value : null;
    const alertOk = alertRes.status === 'fulfilled' ? alertRes.value : null;
    const anomOk = anomRes.status === 'fulfilled' ? anomRes.value : null;
    const recOk = recRes.status === 'fulfilled' ? recRes.value : null;

    const firstFailed = [projRes, alertRes, anomRes, recRes].find(
      (r) => r.status === 'rejected' && !r.reason?.isAborted
    );
    if (firstFailed) {
      const err = firstFailed.reason;
      setLiveError({ status: err?.status || 0, code: err?.code || 'API_ERROR', message: err?.message });
    } else {
      setLiveError(null);
    }

    if (projOk || alertOk || anomOk || recOk) {
      const openRecs = recOk
        ? (recOk.recommendations || []).filter((r) => r.status === 'OPEN').length
        : null;
      const breaching = projOk
        ? (projOk.projects || []).filter(
            (p) => p.effective_tier === 'CRIT' || p.effective_tier === 'FORECAST_CRIT' || p.effective_tier === 'WARN'
          ).length
        : null;
      setLiveSummary({
        asOf: projOk?.as_of || '',
        period: projOk?.billing_period || '',
        projectCount: projOk ? (projOk.projects || []).length : null,
        breachingCount: breaching,
        totalSpend: projOk ? (projOk.allocation?.total_spend ?? null) : null,
        tagCoveragePct: projOk ? (projOk.allocation?.tag_coverage_pct ?? null) : null,
        freshnessStatus: projOk ? (projOk.freshness?.status || 'UNKNOWN') : null,
        alertsCount: alertOk ? (alertOk.alerts || []).length : null,
        anomaliesCount: anomOk ? (anomOk.current?.anomalies || []).length : null,
        openRecsCount: openRecs,
      });
    } else {
      setLiveSummary(null);
    }
    setLiveLoading(false);
  }, [auth.signedIn, auth.token]);

  useEffect(() => {
    const controller = new AbortController();
    loadLiveSummary(controller.signal);
    return () => controller.abort();
  }, [loadLiveSummary]);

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

  const prob = PROBLEM_DATA[probMode];

  return (
    <div>
      {/* HERO SECTION */}
      <section className="relative pt-32 pb-16 px-4 sm:px-6 overflow-hidden bg-ground">
        <OrbitalVortexCanvas pulseCount={pulseCount} />

        <div className="relative z-10 max-w-6xl mx-auto">
          <div className="max-w-6xl mx-auto text-center flex flex-col items-center gap-6">
            <h1 className="hero-display-navy">
              Daily AWS spend clarity
              <br />
              without month end surprises
            </h1>

            <p className="body-3 text-inkSecondary max-w-[680px] bg-ground/80 backdrop-blur-sm rounded-xl px-4 py-2">
              Shared cloud accounts get one bill, and nobody sees which project is overspending until the month ends. CloudWard checks spend per project every day, forecasts month end totals, and sends the owner one clear alert naming the exact cost driver.
            </p>

            <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
              <Link to={auth.signedIn ? '/admin' : '/login'} className="inline-flex items-center gap-2 btn-primary button-md">
                <span>{auth.signedIn ? 'Open Budget Console' : 'Sign in to explore'}</span>
                <svg width="18" height="18" viewBox="0 0 256 256" fill="none" stroke="currentColor" strokeWidth="20" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <line x1="40" y1="128" x2="216" y2="128" />
                  <polyline points="144 56 216 128 144 200" />
                </svg>
              </Link>
              {auth.signedIn && (
                <>
                  <Link to="/finops" className="btn-secondary button-md">
                    FinOps Insights
                  </Link>
                  <Link to="/simulator" className="btn-secondary button-md">
                    Offline Simulator
                  </Link>
                </>
              )}
              <p className="w-full caption-2 text-inkMuted bg-ground/80 backdrop-blur-sm px-3 py-1 rounded-lg">
                Built for shared AWS accounts · About $1 to $3 per month for 50 projects
              </p>
            </div>
          </div>

          {auth.signedIn && (
            <section className="mt-10 max-w-5xl mx-auto space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="title-2 text-inkPrimary">Live workspace pulse</h2>
                <button
                  type="button"
                  onClick={() => loadLiveSummary()}
                  disabled={liveLoading}
                  className="btn-secondary button-xsm"
                >
                  {liveLoading ? 'Refreshing...' : 'Refresh pulse'}
                </button>
              </div>
              <ApiErrorBanner error={liveError} onRetry={() => loadLiveSummary()} />
              {liveLoading && !liveSummary ? (
                <div className="bg-card/95 border border-line rounded-2xl p-6 caption-2 font-mono text-inkMuted">
                  Loading live project, alert, FinOps, and intelligence summary...
                </div>
              ) : liveSummary ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 font-mono">
                  <Link to="/admin" {...cardMotionProps} className="cloud-hover-card bg-card/95 border border-line rounded-2xl p-5 space-y-1">
                    <div className="caption-5 text-inkMuted">Monitored Spend ({liveSummary.period || 'N/A'})</div>
                    <div className="heading-4 text-navyDeep">{formatCurrency(liveSummary.totalSpend)}</div>
                    <div className="caption-5 text-inkSecondary">
                      {liveSummary.projectCount ?? 'N/A'} projects · {liveSummary.breachingCount ?? 'N/A'} breaching &rarr;
                    </div>
                  </Link>
                  <Link to="/alerts" {...cardMotionProps} className="cloud-hover-card bg-card/95 border border-line rounded-2xl p-5 space-y-1">
                    <div className="caption-5 text-inkMuted">Recorded Alerts</div>
                    <div className="heading-4 text-critText">{liveSummary.alertsCount ?? 'N/A'}</div>
                    <div className="caption-5 text-inkSecondary">Inspect alert outbox &amp; summaries &rarr;</div>
                  </Link>
                  <Link to="/finops" {...cardMotionProps} className="cloud-hover-card bg-card/95 border border-line rounded-2xl p-5 space-y-1">
                    <div className="caption-5 text-inkMuted">Tag Coverage &amp; Freshness</div>
                    <div className="heading-4 text-navyBright">{formatPct(liveSummary.tagCoveragePct)}</div>
                    <div className="flex items-center gap-2 pt-0.5">
                      <span className={`px-2 py-0.5 rounded border caption-5 ${tierBadgeClass(liveSummary.freshnessStatus)}`}>
                        {liveSummary.freshnessStatus || 'UNKNOWN'}
                      </span>
                      <span className="caption-5 text-inkSecondary">FinOps &rarr;</span>
                    </div>
                  </Link>
                  <Link to="/intelligence" {...cardMotionProps} className="cloud-hover-card bg-card/95 border border-line rounded-2xl p-5 space-y-1">
                    <div className="caption-5 text-inkMuted">Cost Intelligence</div>
                    <div className="heading-4 text-navyDeep">
                      {liveSummary.anomaliesCount ?? 'N/A'} anom · {liveSummary.openRecsCount ?? 'N/A'} open
                    </div>
                    <div className="caption-5 text-inkSecondary">Anomalies &amp; recommendations &rarr;</div>
                  </Link>
                </div>
              ) : null}
            </section>
          )}

          {/* Sample Illustrative lab-ml Alert Preview Card */}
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
                  <span>Sample illustration · user:Project = lab-ml</span>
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
                <div className="caption-5 text-inkSecondary">Sample budget rule</div>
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
                <span>Alert routed once to <span className="font-mono text-navyDeep">maya.lin@example.edu</span></span>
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
      <section id="problem" className="py-16 px-4 sm:px-6 reveal-section scroll-mt-24">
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
                    <span>Without CloudWard: one opaque invoice</span>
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
                    <span>With CloudWard: daily per project attribution</span>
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
      <section className="relative py-16 px-4 sm:px-6 overflow-hidden">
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
      <section id="how-it-works" className="py-16 px-4 sm:px-6 reveal-section scroll-mt-24">
        <div className="max-w-6xl mx-auto space-y-10">
          <div className="max-w-[680px] space-y-3">
            <div className="caption-3 text-cobalt uppercase tracking-wider">How CloudWard works</div>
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
      <section id="explore" className="py-16 px-4 sm:px-6 reveal-section scroll-mt-24">
        <div className="max-w-6xl mx-auto space-y-8">
          <div className="max-w-[680px] space-y-3">
            <div className="caption-3 text-cobalt uppercase tracking-wider">Explore the platform</div>
            <h2 className="heading-3 text-inkPrimary">Inspect every layer of CloudWard</h2>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {[
              { to: '/admin', title: 'Budget management', desc: 'Configure project budgets, thresholds, and run live spend evaluations.', cta: 'Open Budgets' },
              { to: '/alerts', title: 'Alerts & summaries', desc: 'Inspect deduplicated outbox alerts, triggers, and breach summary snapshots.', cta: 'Open Alerts' },
              { to: '/finops', title: 'FinOps insights', desc: 'Review tag coverage, data freshness, MTD trends, forecast maturity, and accounts.', cta: 'Open FinOps' },
              { to: '/intelligence', title: 'Cost intelligence', desc: 'Explore statistical cost anomalies, forecast backtests, and FinOps recommendations.', cta: 'Open Intelligence' },
              { to: '/architecture', title: 'Architecture', desc: 'Explore all 9 serverless AWS steps, engineering pillars, and monthly cost breakdown.', cta: 'View pipeline' },
              { to: '/simulator', title: 'Offline simulator', desc: 'Replay lab-ml breach scenarios locally and verify MIN_FORECAST_DAYS = 7 and breach identity rules.', cta: 'Launch simulator' },
              { to: '/docs', title: 'Docs and FAQ', desc: 'Track the deployment checklist and review Phase 1–4 architecture answers.', cta: 'Read docs' },
            ].map((card) => (
              <Link
                key={card.to}
                to={auth.signedIn ? card.to : '/login'}
                state={auth.signedIn ? undefined : { from: card.to }}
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
      <section id="cost-estimate" className="py-16 px-4 sm:px-6 reveal-section scroll-mt-24">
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
              <h3 className="title-2 text-inkPrimary">Deploy CloudWard locally or on AWS</h3>
              <p className="body-6 text-inkSecondary">
                Follow the 5-step AWS SAM setup guide and interactive checklist in Docs, or open the Admin console to inspect live budgets from your local server.
              </p>
              <div className="rounded-lg bg-inset border border-line p-3 font-mono caption-4 text-navyDeep space-y-1">
                <div>Local: python scripts/serve.py --port 8080</div>
                <div>AWS: sam build -t deploy/template.yaml &amp;&amp; sam deploy --guided</div>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <Link to={auth.signedIn ? '/docs' : '/login'} className="btn-primary button-sm">
                  {auth.signedIn ? 'Open deployment docs' : 'Sign in to view docs'}
                </Link>
                <Link to={auth.signedIn ? '/admin' : '/login'} className="btn-secondary button-sm">
                  {auth.signedIn ? 'Open Admin console' : 'Open console'}
                </Link>
              </div>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}

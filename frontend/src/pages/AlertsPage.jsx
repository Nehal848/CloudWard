import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { getAlerts, getProjects, getSummary } from '../api/client';
import { ApiErrorBanner, EmptyStateCard, LoadingCard } from '../components/StatusFeedback';
import { useAuth } from '../context/AuthContext';
import { cardMotionProps } from '../utils/cardMotion';
import {
  formatBudget,
  formatCurrency,
  formatPct,
  formatTimestamp,
  tierBadgeClass,
} from '../utils/formatters';

function toErrorObj(err) {
  if (!err || err.isAborted) return null;
  return { status: err.status || 0, code: err.code || 'API_ERROR', message: err.message };
}

export default function AlertsPage() {
  const { auth } = useAuth();
  const [loading, setLoading] = useState(true);
  const [alertsError, setAlertsError] = useState(null);
  const [projectsError, setProjectsError] = useState(null);
  const [alerts, setAlerts] = useState([]);
  const [tierFilter, setTierFilter] = useState('ALL');
  const [projects, setProjects] = useState([]);
  const [meta, setMeta] = useState({ asOf: '', billingPeriod: '', runId: '' });

  const [selectedAlertId, setSelectedAlertId] = useState('');
  const [summaryLoading, setSummaryLoading] = useState(false);
  const [summaryError, setSummaryError] = useState(null);
  const [summary, setSummary] = useState(null);

  const reqSeqRef = useRef(0);
  const sumSeqRef = useRef(0);
  const sumAbortRef = useRef(null);

  const loadData = useCallback(async (signal) => {
    const seq = ++reqSeqRef.current;
    setLoading(true);

    const [alertOutcome, projOutcome] = await Promise.allSettled([
      getAlerts(auth.token, { signal }),
      getProjects(auth.token, { signal }),
    ]);
    if (seq !== reqSeqRef.current || signal?.aborted) return;

    if (alertOutcome.status === 'fulfilled') {
      setAlerts([...(alertOutcome.value.alerts || [])].reverse());
      setAlertsError(null);
    } else if (!alertOutcome.reason?.isAborted) {
      setAlertsError(toErrorObj(alertOutcome.reason));
    }

    if (projOutcome.status === 'fulfilled') {
      const projRes = projOutcome.value;
      setProjects(projRes.projects || []);
      setMeta({
        asOf: projRes.as_of || '',
        billingPeriod: projRes.billing_period || '',
        runId: projRes.run_id || '',
      });
      setProjectsError(null);
    } else if (!projOutcome.reason?.isAborted) {
      setProjectsError(toErrorObj(projOutcome.reason));
    }

    setLoading(false);
  }, [auth.token]);

  useEffect(() => {
    const controller = new AbortController();
    loadData(controller.signal);
    return () => {
      controller.abort();
      if (sumAbortRef.current) sumAbortRef.current.abort();
    };
  }, [loadData]);

  async function handleInspectSummary(alertId) {
    if (sumAbortRef.current) sumAbortRef.current.abort();
    const controller = new AbortController();
    sumAbortRef.current = controller;

    const seq = ++sumSeqRef.current;
    setSelectedAlertId(alertId);
    setSummaryLoading(true);
    setSummaryError(null);
    setSummary(null);
    try {
      const data = await getSummary(auth.token, alertId, { signal: controller.signal });
      if (seq !== sumSeqRef.current) return;
      setSummary(data);
    } catch (err) {
      if (err?.isAborted || seq !== sumSeqRef.current) return;
      setSummaryError(toErrorObj(err));
    } finally {
      if (seq === sumSeqRef.current) setSummaryLoading(false);
    }
  }

  return (
    <div className="pt-32 pb-20 px-4 sm:px-6 max-w-6xl mx-auto space-y-10">
      <header className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
        <div className="max-w-[680px] space-y-3">
          <nav aria-label="Breadcrumb" className="caption-3 text-inkMuted flex items-center gap-2">
            <Link to="/" className="hover:text-inkPrimary transition-colors duration-300">Overview</Link>
            <span>/</span>
            <span className="text-cobalt">Alerts &amp; Summaries</span>
          </nav>
          <h1 className="heading-2 text-inkPrimary">Budget breach alerts &amp; summaries</h1>
          <p className="body-3 text-inkSecondary">
            View deduplicated alerts recorded by the backend outbox and inspect detailed breach summary snapshots with severity and trigger attribution.
          </p>
          {meta.billingPeriod && (
            <p className="caption-2 font-mono text-inkMuted">
              Period {meta.billingPeriod} · As of {meta.asOf} · Run {meta.runId}
            </p>
          )}
        </div>

        <button type="button" onClick={() => loadData()} disabled={loading} className="btn-secondary button-sm self-start">
          {loading ? 'Refreshing...' : 'Refresh alerts'}
        </button>
      </header>

      {loading ? (
        <LoadingCard message="Loading alert history and current project breach states..." />
      ) : (
        <>
          <section className="space-y-4">
            <h2 className="title-2 text-inkPrimary">Current project breach states</h2>
            <ApiErrorBanner error={projectsError} onRetry={() => loadData()} />
            {!projectsError && projects.length === 0 ? (
              <EmptyStateCard title="No monitored projects" message="No project monitoring records were returned by the backend." />
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
                {projects.map((p) => (
                  <article key={p.project_id} {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-4 space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="title-4 font-mono text-navyDeep">{p.project_id}</span>
                      <span className={`px-2 py-0.5 rounded border caption-5 font-mono ${tierBadgeClass(p.effective_tier)}`}>
                        {p.display_tier}
                      </span>
                    </div>
                    <div className="caption-4 font-mono text-inkSecondary">
                      {formatCurrency(p.spend)} / {formatBudget(p.monthly_budget)} ({formatPct(p.pct_used)})
                    </div>
                    <div className="caption-5 text-inkMuted space-y-0.5">
                      <div>Trigger: <span className="font-mono text-inkPrimary">{p.trigger || 'N/A'}</span></div>
                      <div>Last alert: <span className="font-mono">{formatTimestamp(p.last_alert_at)}</span></div>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
            <section className="lg:col-span-7 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="title-2 text-inkPrimary">Emitted alerts ({alerts.length})</h2>
                <div className="flex flex-wrap items-center gap-1" role="tablist" aria-label="Filter alerts by tier">
                  {['ALL', 'CRIT', 'FORECAST_CRIT', 'WARN', 'WATCH'].map((t) => (
                    <button
                      key={t}
                      type="button"
                      role="tab"
                      aria-selected={tierFilter === t}
                      onClick={() => setTierFilter(t)}
                      className={`px-2.5 py-1 rounded-lg caption-5 font-mono transition-colors ${
                        tierFilter === t ? 'bg-navyMid text-white' : 'bg-inset text-inkSecondary hover:text-inkPrimary'
                      }`}
                    >
                      {t === 'ALL' ? 'All' : t === 'FORECAST_CRIT' ? 'CRIT (fc)' : t}
                    </button>
                  ))}
                </div>
              </div>

              <ApiErrorBanner error={alertsError} onRetry={() => loadData()} />

              {!alertsError && alerts.length === 0 ? (
                <EmptyStateCard
                  title="No emitted alerts yet"
                  message="Run a budget check on the Admin console when a project meets or exceeds WATCH (50%), WARN (80%), CRIT (100%), or FORECAST_CRIT."
                />
              ) : (
                <div className="space-y-3">
                  {alerts
                    .filter((a) => tierFilter === 'ALL' || a.effective_tier === tierFilter)
                    .map((a) => {
                    const isSelected = a.alert_id === selectedAlertId;
                    const topDrivers = (a.top_drivers || [])
                      .slice(0, 3)
                      .map((d) => `${d.service}: ${formatCurrency(d.amount)} (${formatPct(d.share_pct, { decimals: 0 })})`)
                      .join(' · ');
                    return (
                      <article
                        key={a.alert_id}
                        {...cardMotionProps}
                        className={`cloud-hover-card rounded-2xl border p-5 space-y-3 ${
                          isSelected ? 'bg-inset border-navyMid' : 'bg-card border-line'
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="title-3 font-mono text-navyDeep">{a.project_id}</span>
                            <span className={`px-2 py-0.5 rounded border caption-5 font-mono ${tierBadgeClass(a.effective_tier)}`}>
                              {a.display_tier || a.effective_tier}
                            </span>
                            <span className="px-2 py-0.5 rounded bg-inset border border-line caption-5 font-mono text-inkSecondary">
                              trigger: {a.trigger || 'N/A'}
                            </span>
                          </div>
                          <span className="px-2 py-0.5 rounded bg-calmBg border border-calmBorder caption-5 font-mono text-calmText">
                            {a.notification_status || 'Outbox recorded'}
                          </span>
                        </div>

                        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 caption-4 font-mono text-inkSecondary">
                          <div>Spend: <span className="text-navyDeep">{formatCurrency(a.spend)} ({formatPct(a.pct_used)})</span></div>
                          <div>Budget: <span className="text-navyDeep">{formatBudget(a.monthly_budget)}</span></div>
                          <div>Forecast: <span className="text-navyDeep">{formatCurrency(a.forecast_spend)} ({formatPct(a.forecast_pct, { decimals: 0 })})</span></div>
                        </div>

                        <div className="caption-2 text-inkSecondary space-y-1">
                          <div>Owner: <span className="font-mono text-inkPrimary">{a.owner_name} ({a.owner_email})</span> {a.sms_enabled ? '· SMS enabled' : ''}</div>
                          <div>Drivers: <span className="font-mono">{topDrivers || 'N/A'}</span></div>
                          <div className="caption-5 font-mono text-inkMuted break-all">
                            Alert ID: {a.alert_id} · Emitted: {formatTimestamp(a.created_at)}
                          </div>
                        </div>

                        <div className="pt-1">
                          <button
                            type="button"
                            onClick={() => handleInspectSummary(a.alert_id)}
                            className="btn-secondary button-xsm"
                          >
                            {isSelected ? 'Viewing summary' : 'Inspect breach summary'}
                          </button>
                        </div>
                      </article>
                    );
                  })}
                </div>
              )}
            </section>

            <section className="lg:col-span-5 space-y-4">
              <h2 className="title-2 text-inkPrimary">Breach summary snapshot</h2>

              {!selectedAlertId && (
                <EmptyStateCard
                  title="Select an alert"
                  message="Click Inspect breach summary on any alert to load GET /api/summaries/{alert_id}."
                />
              )}

              {summaryLoading && <LoadingCard message={`Loading summary ${selectedAlertId}...`} />}

              {summaryError && <ApiErrorBanner error={summaryError} onRetry={() => handleInspectSummary(selectedAlertId)} />}

              {summary && !summaryLoading && (
                <article {...cardMotionProps} className="cloud-hover-card bg-card border border-lineStrong rounded-2xl p-5 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-line">
                    <div>
                      <div className="title-3 font-mono text-navyDeep">{summary.project_id}</div>
                      <div className="caption-5 font-mono text-inkMuted">{summary.billing_period} · as of {summary.as_of}</div>
                    </div>
                    <span className={`px-2.5 py-0.5 rounded border caption-5 font-mono ${tierBadgeClass(summary.tier)}`}>
                      {summary.display_tier || summary.tier}
                    </span>
                  </div>

                  <dl className="grid grid-cols-2 gap-3 caption-4 font-mono">
                    <div className="rounded-lg bg-inset border border-line p-2.5">
                      <dt className="caption-5 text-inkMuted">Actual Spend</dt>
                      <dd className="text-navyDeep">{formatCurrency(summary.spend)} ({formatPct(summary.pct_used)})</dd>
                    </div>
                    <div className="rounded-lg bg-inset border border-line p-2.5">
                      <dt className="caption-5 text-inkMuted">Projected Spend</dt>
                      <dd className="text-navyDeep">{formatCurrency(summary.forecast_spend)} ({formatPct(summary.forecast_pct, { decimals: 0 })})</dd>
                    </div>
                    <div className="rounded-lg bg-inset border border-line p-2.5">
                      <dt className="caption-5 text-inkMuted">Forecast Method</dt>
                      <dd className="text-inkPrimary">{summary.forecast_method || 'N/A'}</dd>
                    </div>
                    <div className="rounded-lg bg-inset border border-line p-2.5">
                      <dt className="caption-5 text-inkMuted">Trigger Source</dt>
                      <dd className="text-inkPrimary">{summary.trigger || 'N/A'}</dd>
                    </div>
                  </dl>

                  <div className="space-y-1.5">
                    <div className="caption-3 text-inkPrimary">Top cost drivers</div>
                    <ul className="space-y-1 font-mono caption-4 text-inkSecondary">
                      {(summary.top_drivers || []).map((d) => (
                        <li key={d.service} className="flex justify-between rounded bg-subtle border border-line px-2.5 py-1.5">
                          <span>{d.service}</span>
                          <span className="text-navyDeep">{formatCurrency(d.amount)} ({formatPct(d.share_pct)})</span>
                        </li>
                      ))}
                    </ul>
                  </div>

                  {summary.freshness && (
                    <div className="rounded-lg bg-inset border border-line p-3 space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="caption-3 text-inkPrimary">Freshness at breach time</span>
                        <span className={`px-2 py-0.5 rounded border caption-5 font-mono ${tierBadgeClass(summary.freshness.status)}`}>
                          {summary.freshness.status}
                        </span>
                      </div>
                      <p className="caption-5 text-inkSecondary">{summary.freshness.note}</p>
                    </div>
                  )}

                  <div className="caption-5 font-mono text-inkMuted break-all space-y-1 pt-1 border-t border-line">
                    <div>Owner: {summary.owner?.name || 'N/A'} ({summary.owner?.email || 'N/A'})</div>
                    <div>Breach Fingerprint: {summary.fingerprint}</div>
                    <div>Created: {formatTimestamp(summary.created_at)}</div>
                  </div>
                </article>
              )}
            </section>
          </div>
        </>
      )}
    </div>
  );
}

import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { getAlerts, getProjects } from '../api/client';
import { ApiErrorBanner, EmptyStateCard, LoadingCard } from '../components/StatusFeedback';
import { useAuth } from '../context/AuthContext';
import { cardMotionProps } from '../utils/cardMotion';
import { formatBudget, formatCurrency, formatPct, formatTimestamp, tierBadgeClass } from '../utils/formatters';

export default function ProjectDetailPage() {
  const { projectId } = useParams();
  const decodedId = decodeURIComponent(projectId || '');
  const { auth } = useAuth();

  const [project, setProject] = useState(null);
  const [alerts, setAlerts] = useState([]);
  const [meta, setMeta] = useState({ billingPeriod: '', asOf: '' });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadDetail = useCallback(
    async (signal) => {
      setLoading(true);
      setError(null);
      try {
        const [projRes, alertRes] = await Promise.all([
          getProjects(auth.token, { signal }),
          getAlerts(auth.token, { signal }),
        ]);
        if (signal?.aborted) return;
        const found = (projRes.projects || []).find((p) => p.project_id === decodedId) || null;
        setProject(found);
        setMeta({
          billingPeriod: projRes.billing_period || '',
          asOf: projRes.as_of || '',
        });
        setAlerts((alertRes.alerts || []).filter((a) => a.project_id === decodedId));
      } catch (err) {
        if (err?.isAborted) return;
        setError({ status: err?.status || 0, code: err?.code || 'API_ERROR', message: err?.message });
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [auth.token, decodedId]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadDetail(controller.signal);
    return () => controller.abort();
  }, [loadDetail]);

  const fd = project?.forecast_details || {};
  const drivers = project?.top_drivers || [];
  const topThree = drivers.slice(0, 3);

  return (
    <div className="pt-32 pb-20 px-4 sm:px-6 max-w-6xl mx-auto space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-2">
          <nav aria-label="Breadcrumb" className="caption-3 text-inkMuted flex items-center gap-2">
            <Link to="/" className="hover:text-inkPrimary transition-colors">Overview</Link>
            <span>/</span>
            <Link to="/admin" className="hover:text-inkPrimary transition-colors">Budgets</Link>
            <span>/</span>
            <span className="text-cobalt font-mono">{decodedId}</span>
          </nav>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="heading-2 text-inkPrimary font-mono">{decodedId}</h1>
            {project && (
              <span className={`px-2.5 py-1 rounded-lg border caption-4 font-mono ${tierBadgeClass(project.effective_tier)}`}>
                {project.display_tier || project.effective_tier}
              </span>
            )}
          </div>
          {meta.billingPeriod && (
            <p className="caption-2 font-mono text-inkSecondary">
              Period {meta.billingPeriod} · As of {meta.asOf}
              {project?.owner_email ? ` · Owner ${project.owner_email}` : ''}
            </p>
          )}
        </div>
        <Link to="/admin" className="btn-secondary button-sm">
          &larr; Back to Budgets
        </Link>
      </header>

      <ApiErrorBanner error={error} onRetry={() => loadDetail()} />

      {loading ? (
        <LoadingCard message={`Loading spend, forecast, and drivers for ${decodedId}...`} />
      ) : !error && !project ? (
        <EmptyStateCard
          title="Project not found"
          message={`No active project record was returned for "${decodedId}".`}
        />
      ) : project ? (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 font-mono">
            <div {...cardMotionProps} className="cloud-hover-card min-w-0 bg-card border border-line rounded-2xl p-4 sm:p-5 space-y-1">
              <div className="caption-4 text-inkMuted">Actual Spend</div>
              <div className="text-xl leading-7 sm:text-[1.875rem] sm:leading-9 font-semibold tabular-nums text-navyDeep">
                {formatCurrency(project.spend)}
              </div>
              <div className="caption-5 text-inkSecondary">{formatPct(project.pct_used)} of budget</div>
            </div>
            <div {...cardMotionProps} className="cloud-hover-card min-w-0 bg-card border border-line rounded-2xl p-4 sm:p-5 space-y-1">
              <div className="caption-4 text-inkMuted">Monthly Budget</div>
              <div className="text-xl leading-7 sm:text-[1.875rem] sm:leading-9 font-semibold tabular-nums text-navyBright">
                {formatBudget(project.monthly_budget)}
              </div>
              <div className="caption-5 text-inkSecondary">Configured rule</div>
            </div>
            <div {...cardMotionProps} className="cloud-hover-card min-w-0 bg-card border border-line rounded-2xl p-4 sm:p-5 space-y-1">
              <div className="caption-4 text-inkMuted">Month-End Forecast</div>
              <div className="text-xl leading-7 sm:text-[1.875rem] sm:leading-9 font-semibold tabular-nums text-critText">
                {formatCurrency(fd.projected_spend ?? project.forecast_spend)}
              </div>
              <div className="caption-5 text-inkSecondary">
                {formatPct(fd.projected_budget_pct ?? project.forecast_pct)} projected
              </div>
            </div>
            <div {...cardMotionProps} className="cloud-hover-card min-w-0 bg-card border border-line rounded-2xl p-4 sm:p-5 space-y-1">
              <div className="caption-4 text-inkMuted">Forecast Maturity</div>
              <div className="pt-1">
                <span className={`inline-block px-2 py-0.5 rounded border caption-4 ${tierBadgeClass(fd.data_quality)}`}>
                  {fd.data_quality || 'UNKNOWN'}
                </span>
              </div>
              <div className="caption-5 text-inkSecondary">
                {fd.methodology || project.forecast_method || 'N/A'}
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
            <section {...cardMotionProps} className="cloud-hover-card lg:col-span-6 bg-card border border-line rounded-2xl p-6 space-y-4">
              <h2 className="title-2 text-inkPrimary">Top 3 cost drivers</h2>
              {topThree.length === 0 ? (
                <p className="caption-2 text-inkMuted">No service drivers recorded for this project.</p>
              ) : (
                <div className="space-y-3 font-mono">
                  {topThree.map((d, idx) => (
                    <div key={d.service} className="rounded-xl bg-inset border border-line p-3.5 space-y-2">
                      <div className="flex items-center justify-between gap-2 caption-4">
                        <span className="text-navyDeep font-semibold">#{idx + 1} {d.service}</span>
                        <span className="text-inkPrimary tabular-nums">
                          {formatCurrency(d.amount)} ({formatPct(d.share_pct, { decimals: 1 })})
                        </span>
                      </div>
                      <div className="h-1.5 w-full rounded-full bg-card overflow-hidden">
                        <div
                          className="h-full bg-cobalt"
                          style={{ width: `${Math.min(100, Math.max(0, Number(d.share_pct) || 0))}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section {...cardMotionProps} className="cloud-hover-card lg:col-span-6 bg-card border border-line rounded-2xl p-6 space-y-4">
              <h2 className="title-2 text-inkPrimary">Spend by service</h2>
              {drivers.length === 0 ? (
                <p className="caption-2 text-inkMuted">No service breakdown available.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse font-mono caption-4">
                    <thead>
                      <tr className="border-b border-line text-inkMuted">
                        <th className="py-2 pr-3">Service</th>
                        <th className="py-2 pr-3">Spend</th>
                        <th className="py-2 text-right">Share</th>
                      </tr>
                    </thead>
                    <tbody>
                      {drivers.map((d) => (
                        <tr key={d.service} className="border-b border-line last:border-b-0">
                          <td className="py-2 pr-3 text-navyDeep">{d.service}</td>
                          <td className="py-2 pr-3 tabular-nums">{formatCurrency(d.amount)}</td>
                          <td className="py-2 text-right tabular-nums">{formatPct(d.share_pct, { decimals: 1 })}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </div>

          <section {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-6 space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="title-2 text-inkPrimary">Recent alerts ({alerts.length})</h2>
              <Link to="/alerts" className="caption-3 text-cobalt hover:underline">
                Open Alerts &rarr;
              </Link>
            </div>
            {alerts.length === 0 ? (
              <p className="caption-2 text-inkMuted">No emitted alerts for {decodedId}.</p>
            ) : (
              <div className="space-y-2.5 font-mono caption-4">
                {alerts.slice(0, 5).map((a) => (
                  <div key={a.alert_id} className="rounded-xl bg-inset border border-line p-3.5 flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className={`px-2 py-0.5 rounded border caption-5 ${tierBadgeClass(a.effective_tier)}`}>
                        {a.display_tier || a.effective_tier}
                      </span>
                      <span className="text-inkPrimary">{formatCurrency(a.spend)} / {formatBudget(a.monthly_budget)}</span>
                    </div>
                    <span className="caption-5 text-inkMuted">{formatTimestamp(a.created_at)}</span>
                  </div>
                ))}
              </div>
            )}
          </section>
        </>
      ) : null}
    </div>
  );
}

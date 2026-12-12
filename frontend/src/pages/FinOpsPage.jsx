import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { getProjects } from '../api/client';
import { ApiErrorBanner, EmptyStateCard, LoadingCard } from '../components/StatusFeedback';
import { useAuth } from '../context/AuthContext';
import { cardMotionProps } from '../utils/cardMotion';
import { formatCurrency, formatPct, formatTimestamp, tierBadgeClass } from '../utils/formatters';

export default function FinOpsPage() {
  const { auth } = useAuth();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [data, setData] = useState(null);
  const reqSeqRef = useRef(0);

  const loadData = useCallback(async (signal) => {
    const seq = ++reqSeqRef.current;
    setLoading(true);
    try {
      const projData = await getProjects(auth.token, { signal });
      if (seq !== reqSeqRef.current) return;
      setData(projData);
      setError(null);
    } catch (err) {
      if (err?.isAborted || seq !== reqSeqRef.current) return;
      setError({ status: err?.status || 0, code: err?.code || 'API_ERROR', message: err?.message });
    } finally {
      if (seq === reqSeqRef.current) setLoading(false);
    }
  }, [auth.token]);

  useEffect(() => {
    const controller = new AbortController();
    loadData(controller.signal);
    return () => controller.abort();
  }, [loadData]);

  const alloc = data?.allocation;
  const fresh = data?.freshness;
  const hist = data?.historical;
  const acct = data?.account_breakdown;
  const projects = data?.projects || [];

  return (
    <div className="pt-32 pb-20 px-4 sm:px-6 max-w-6xl mx-auto space-y-10">
      <header className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
        <div className="max-w-[700px] space-y-3">
          <nav aria-label="Breadcrumb" className="caption-3 text-inkMuted flex items-center gap-2">
            <Link to="/" className="hover:text-inkPrimary transition-colors duration-300">Overview</Link>
            <span>/</span>
            <span className="text-cobalt">FinOps Insights</span>
          </nav>
          <h1 className="heading-2 text-inkPrimary">Allocation, freshness &amp; forecast maturity</h1>
          <p className="body-3 text-inkSecondary">
            Phase 3 FinOps metrics computed strictly by the backend: positive-spend tag coverage, credit separation, billing data lag, comparable MTD trends, and account attribution.
          </p>
          {data?.billing_period && (
            <p className="caption-2 font-mono text-inkMuted">
              Period {data.billing_period} · As of {data.as_of} · Run {data.run_id}
            </p>
          )}
        </div>

        <button type="button" onClick={() => loadData()} disabled={loading} className="btn-secondary button-sm self-start">
          {loading ? 'Refreshing...' : 'Refresh FinOps data'}
        </button>
      </header>

      <ApiErrorBanner error={error} onRetry={() => loadData()} />

      {loading ? (
        <LoadingCard message="Loading Phase 3 FinOps visibility metrics..." />
      ) : !data ? (
        <EmptyStateCard title="No FinOps data available" message="Retry loading backend monitoring data." />
      ) : (
        <>
          {/* 1. Data Freshness & 2. Tag Allocation Overview */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <section {...cardMotionProps} className="cloud-hover-card lg:col-span-5 bg-card border border-line rounded-2xl p-6 space-y-4">
              <div className="flex items-center justify-between gap-2">
                <h2 className="title-2 text-inkPrimary">Data freshness</h2>
                <span className={`px-2.5 py-0.5 rounded border caption-4 font-mono ${tierBadgeClass(fresh?.status)}`}>
                  {fresh?.status || 'UNKNOWN'}
                </span>
              </div>

              {!fresh ? (
                <p className="caption-2 text-inkMuted">Freshness metadata not returned.</p>
              ) : (
                <div className="space-y-3">
                  <dl className="grid grid-cols-2 gap-3 font-mono caption-4">
                    <div className="rounded-lg bg-inset border border-line p-2.5">
                      <dt className="caption-5 text-inkMuted">Latest usage date</dt>
                      <dd className="text-navyDeep">{fresh.latest_usage_date || 'N/A'}</dd>
                    </div>
                    <div className="rounded-lg bg-inset border border-line p-2.5">
                      <dt className="caption-5 text-inkMuted">Data lag</dt>
                      <dd className="text-navyDeep">
                        {fresh.lag_days !== null && fresh.lag_days !== undefined ? `${fresh.lag_days} day(s)` : 'N/A'}
                      </dd>
                    </div>
                    <div className="rounded-lg bg-inset border border-line p-2.5">
                      <dt className="caption-5 text-inkMuted">Ingested at</dt>
                      <dd className="text-inkPrimary">{formatTimestamp(fresh.ingested_at)}</dd>
                    </div>
                    <div className="rounded-lg bg-inset border border-line p-2.5">
                      <dt className="caption-5 text-inkMuted">Delay source</dt>
                      <dd className="text-inkPrimary">{fresh.delay_source || 'N/A'}</dd>
                    </div>
                  </dl>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`px-2.5 py-1 rounded-lg border caption-5 font-mono ${
                      fresh.is_provisional ? 'bg-warnBg border-warnBorder text-warnText' : 'bg-calmBg border-calmBorder text-calmText'
                    }`}>
                      {fresh.is_provisional ? 'Provisional charges (subject to backfill)' : 'Finalized window'}
                    </span>
                    <span className="caption-5 font-mono text-inkMuted">
                      {fresh.active_usage_days ?? 0} active day(s) · {fresh.days_without_usage_in_span ?? 'N/A'} gap day(s)
                    </span>
                  </div>
                  <p className="caption-2 text-inkSecondary">{fresh.note}</p>
                </div>
              )}
            </section>

            <section {...cardMotionProps} className="cloud-hover-card lg:col-span-7 bg-card border border-line rounded-2xl p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="title-2 text-inkPrimary">Tag allocation &amp; coverage</h2>
                  <p className="caption-4 text-inkMuted">
                    Basis: {alloc?.coverage_basis || 'positive_eligible_spend'} (credits tracked separately)
                  </p>
                </div>
                <span className="px-3 py-1 rounded-lg bg-inset border border-line font-mono title-3 text-navyDeep">
                  {alloc?.tag_coverage_pct !== null && alloc?.tag_coverage_pct !== undefined
                    ? `${formatPct(alloc.tag_coverage_pct)} coverage`
                    : 'N/A (zero positive spend)'}
                </span>
              </div>

              {!alloc ? (
                <p className="caption-2 text-inkMuted">Allocation breakdown unavailable.</p>
              ) : (
                <div className="space-y-4">
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 font-mono caption-4">
                    <div className="rounded-lg bg-inset border border-line p-2.5">
                      <div className="caption-5 text-inkMuted">Tagged positive</div>
                      <div className="text-calmText font-semibold">{formatCurrency(alloc.tagged_positive_spend)}</div>
                    </div>
                    <div className="rounded-lg bg-inset border border-line p-2.5">
                      <div className="caption-5 text-inkMuted">Unassigned positive</div>
                      <div className="text-warnText font-semibold">{formatCurrency(alloc.unassigned_positive_spend)}</div>
                    </div>
                    <div className="rounded-lg bg-inset border border-line p-2.5">
                      <div className="caption-5 text-inkMuted">Unbudgeted tagged</div>
                      <div className="text-navyDeep">{formatCurrency(alloc.unbudgeted_tagged_spend)}</div>
                    </div>
                    <div className="rounded-lg bg-inset border border-line p-2.5">
                      <div className="caption-5 text-inkMuted">Credits / refunds</div>
                      <div className="text-inkPrimary">{formatCurrency(alloc.credits_total)}</div>
                    </div>
                    <div className="rounded-lg bg-inset border border-line p-2.5">
                      <div className="caption-5 text-inkMuted">Tagged net spend</div>
                      <div className="text-inkPrimary">{formatCurrency(alloc.tagged_spend)}</div>
                    </div>
                    <div className="rounded-lg bg-inset border border-line p-2.5">
                      <div className="caption-5 text-inkMuted">Total monitored net</div>
                      <div className="text-navyDeep font-semibold">{formatCurrency(alloc.total_spend)}</div>
                    </div>
                  </div>

                  {(alloc.missing_attribution || []).length > 0 && (
                    <div className="rounded-xl bg-warnBg/60 border border-warnBorder p-3 caption-4 text-warnText space-y-1">
                      <div className="font-semibold">Missing attribution breakdown</div>
                      {alloc.missing_attribution.map((m) => (
                        <div key={`${m.project_id}_${m.reason}`} className="font-mono">
                          {m.project_id} ({m.reason}): {formatCurrency(m.positive_spend)} positive / {formatCurrency(m.spend)} net
                        </div>
                      ))}
                    </div>
                  )}

                  {(alloc.service_attribution || []).length > 0 && (
                    <div>
                      <div className="md:hidden caption-5 font-mono text-inkMuted mb-1.5 flex items-center justify-between">
                        <span>Swipe table horizontally for all columns</span>
                        <span aria-hidden="true" className="shrink-0">&larr; &rarr;</span>
                      </div>
                      <div className="overflow-x-auto pb-1">
                        <table className="w-full min-w-[440px] text-left border-collapse font-mono caption-4">
                        <thead>
                          <tr className="border-b border-line text-inkMuted">
                            <th className="py-2 pr-3">Service</th>
                            <th className="py-2 pr-3">Tagged</th>
                            <th className="py-2 pr-3">Unassigned</th>
                            <th className="py-2 pr-3">Credits</th>
                            <th className="py-2 text-right">Coverage</th>
                          </tr>
                        </thead>
                        <tbody>
                          {alloc.service_attribution.map((s) => (
                            <tr key={s.service} className="border-b border-line last:border-b-0">
                              <td className="py-2 pr-3 text-navyDeep">{s.service}</td>
                              <td className="py-2 pr-3 text-inkSecondary">{formatCurrency(s.tagged_spend)}</td>
                              <td className="py-2 pr-3 text-warnText">{formatCurrency(s.unassigned_spend)}</td>
                              <td className="py-2 pr-3 text-inkMuted">{formatCurrency(s.credits_total)}</td>
                              <td className="py-2 text-right text-navyBright">{formatPct(s.tag_coverage_pct)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </section>
          </div>

          {/* 3. Historical MTD Comparison */}
          <section {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-6 space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="title-2 text-inkPrimary">MTD vs comparable prior-month period</h2>
                <p className="caption-2 text-inkSecondary">
                  Compares month-to-date through {hist?.current_cutoff || 'N/A'} against prior month through {hist?.previous_cutoff || 'N/A'} (not full-month growth).
                </p>
              </div>
              {hist && (
                <div className="flex flex-wrap items-center gap-2 font-mono caption-5">
                  <span className="px-2.5 py-1 rounded bg-inset border border-line text-navyDeep">
                    Status: {hist.comparison_status}
                  </span>
                  {hist.is_partial_comparison && (
                    <span className="px-2.5 py-1 rounded bg-warnBg border border-warnBorder text-warnText">
                      Partial / incomplete comparison
                    </span>
                  )}
                  {hist.contains_credits_or_adjustments && (
                    <span className="px-2.5 py-1 rounded bg-watchBg border border-watchBorder text-watchText">
                      Includes credits/adjustments
                    </span>
                  )}
                </div>
              )}
            </div>

            {!hist ? (
              <p className="caption-2 text-inkMuted">Historical comparison unavailable.</p>
            ) : (
              <>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 font-mono">
                  <div className="rounded-xl bg-inset border border-line p-4">
                    <div className="caption-5 text-inkMuted">Current MTD ({hist.current_period})</div>
                    <div className="heading-5 text-navyDeep">{formatCurrency(hist.current_spend)}</div>
                  </div>
                  <div className="rounded-xl bg-inset border border-line p-4">
                    <div className="caption-5 text-inkMuted">Prior Comparable MTD ({hist.previous_period})</div>
                    <div className="heading-5 text-inkSecondary">{formatCurrency(hist.previous_spend)}</div>
                  </div>
                  <div className="rounded-xl bg-inset border border-line p-4">
                    <div className="caption-5 text-inkMuted">MTD Delta / % Change</div>
                    <div className="heading-5 text-navyBright">
                      {formatCurrency(hist.delta_amount, { signed: true })} ({formatPct(hist.mom_change_pct, { signed: true })})
                    </div>
                  </div>
                </div>

                <p className="caption-2 text-inkSecondary bg-subtle border border-line rounded-xl px-4 py-3">
                  {hist.comparison_note}
                </p>

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                  <div>
                    <h3 className="title-4 text-inkPrimary mb-2">Project comparison</h3>
                    {(hist.projects || []).length === 0 ? (
                      <p className="caption-2 text-inkMuted">No project historical rows.</p>
                    ) : (
                      <div>
                        <div className="md:hidden caption-5 font-mono text-inkMuted mb-1.5 flex items-center justify-between">
                          <span>Swipe horizontally to compare MTD columns</span>
                          <span aria-hidden="true" className="shrink-0">&larr; &rarr;</span>
                        </div>
                        <div className="overflow-x-auto pb-1">
                          <table className="w-full min-w-[420px] text-left border-collapse font-mono caption-4">
                          <thead>
                            <tr className="border-b border-line text-inkMuted">
                              <th className="py-2 pr-2">Project</th>
                              <th className="py-2 pr-2">Current MTD</th>
                              <th className="py-2 pr-2">Prior MTD</th>
                              <th className="py-2 text-right">Delta</th>
                            </tr>
                          </thead>
                          <tbody>
                            {hist.projects.map((p) => (
                              <tr key={p.project_id} className="border-b border-line last:border-b-0">
                                <td className="py-2 pr-2 text-navyDeep">{p.project_id}</td>
                                <td className="py-2 pr-2">{formatCurrency(p.current_spend)}</td>
                                <td className="py-2 pr-2">{formatCurrency(p.previous_spend)}</td>
                                <td className="py-2 text-right">
                                  {formatCurrency(p.delta_amount, { signed: true })} ({formatPct(p.mom_change_pct, { signed: true })})
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                        </div>
                      </div>
                    )}
                  </div>

                  <div>
                    <h3 className="title-4 text-inkPrimary mb-2">Service comparison</h3>
                    {(hist.services || []).length === 0 ? (
                      <p className="caption-2 text-inkMuted">No service historical rows.</p>
                    ) : (
                      <div>
                        <div className="md:hidden caption-5 font-mono text-inkMuted mb-1.5 flex items-center justify-between">
                          <span>Swipe horizontally to compare MTD columns</span>
                          <span aria-hidden="true" className="shrink-0">&larr; &rarr;</span>
                        </div>
                        <div className="overflow-x-auto pb-1">
                          <table className="w-full min-w-[420px] text-left border-collapse font-mono caption-4">
                          <thead>
                            <tr className="border-b border-line text-inkMuted">
                              <th className="py-2 pr-2">Service</th>
                              <th className="py-2 pr-2">Current MTD</th>
                              <th className="py-2 pr-2">Prior MTD</th>
                              <th className="py-2 text-right">Delta</th>
                            </tr>
                          </thead>
                          <tbody>
                            {hist.services.map((s) => (
                              <tr key={s.service} className="border-b border-line last:border-b-0">
                                <td className="py-2 pr-2 text-navyDeep">{s.service}</td>
                                <td className="py-2 pr-2">{formatCurrency(s.current_spend)}</td>
                                <td className="py-2 pr-2">{formatCurrency(s.previous_spend)}</td>
                                <td className="py-2 text-right">
                                  {formatCurrency(s.delta_amount, { signed: true })} ({formatPct(s.mom_change_pct, { signed: true })})
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              </>
            )}
          </section>

          {/* 4. Forecast Details & Maturity */}
          <section {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="title-2 text-inkPrimary">Forecast details &amp; data maturity</h2>
                <p className="caption-2 text-inkSecondary">
                  Maturity badges (<span className="font-mono">INSUFFICIENT_DATA</span>, <span className="font-mono">PROVISIONAL</span>, <span className="font-mono">ESTABLISHED</span>) reflect billing data availability only, not prediction accuracy.
                </p>
              </div>
            </div>

            {projects.length === 0 ? (
              <EmptyStateCard title="No project forecasts" message="No active project forecast records available." />
            ) : (
              <>
                <div className="md:hidden space-y-3 font-mono">
                  {projects.map((p) => {
                    const fd = p.forecast_details || {};
                    return (
                      <article key={p.project_id} className="rounded-xl bg-inset/50 border border-line p-3.5 space-y-2.5">
                        <div className="flex items-start justify-between gap-2">
                          <span className="font-semibold text-navyDeep">{p.project_id}</span>
                          <span className={`px-2 py-0.5 rounded border caption-5 ${tierBadgeClass(fd.data_quality)}`}>
                            {fd.data_quality || 'UNKNOWN'}
                          </span>
                        </div>
                        <div className="grid grid-cols-3 gap-2 caption-5">
                          <div>
                            <span className="text-inkMuted block">Actual</span>
                            <span className="text-inkPrimary tabular-nums">{formatCurrency(fd.actual_spend ?? p.spend)}</span>
                          </div>
                          <div>
                            <span className="text-inkMuted block">Projected</span>
                            <span className="text-navyDeep font-semibold tabular-nums">{formatCurrency(fd.projected_spend ?? p.forecast_spend)}</span>
                          </div>
                          <div>
                            <span className="text-inkMuted block">Projected %</span>
                            <span className="text-inkPrimary tabular-nums">{formatPct(fd.projected_budget_pct ?? p.forecast_pct)}</span>
                          </div>
                        </div>
                        <div className="caption-5 text-inkSecondary">
                          {fd.methodology || p.forecast_method || 'N/A'} · {fd.days_elapsed ?? 'N/A'}d elapsed / {fd.days_remaining ?? 'N/A'}d left
                        </div>
                        {fd.data_quality_reason && (
                          <div className="caption-5 font-sans text-inkMuted">{fd.data_quality_reason}</div>
                        )}
                      </article>
                    );
                  })}
                </div>
                <div className="hidden md:block overflow-x-auto">
                  <table className="w-full text-left border-collapse font-mono caption-4">
                  <thead>
                    <tr className="border-b border-line text-inkMuted">
                      <th className="py-2.5 pr-3">Project</th>
                      <th className="py-2.5 pr-3">Actual</th>
                      <th className="py-2.5 pr-3">Projected Total</th>
                      <th className="py-2.5 pr-3">Projected %</th>
                      <th className="py-2.5 pr-3">Method &amp; Window</th>
                      <th className="py-2.5">Data Maturity (not accuracy)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {projects.map((p) => {
                      const fd = p.forecast_details || {};
                      return (
                        <tr key={p.project_id} className="border-b border-line last:border-b-0 align-top">
                          <td className="py-3 pr-3 font-semibold text-navyDeep">{p.project_id}</td>
                          <td className="py-3 pr-3">{formatCurrency(fd.actual_spend ?? p.spend)}</td>
                          <td className="py-3 pr-3 text-navyDeep">{formatCurrency(fd.projected_spend ?? p.forecast_spend)}</td>
                          <td className="py-3 pr-3">{formatPct(fd.projected_budget_pct ?? p.forecast_pct)}</td>
                          <td className="py-3 pr-3 text-inkSecondary">
                            <div>{fd.methodology || p.forecast_method || 'N/A'}</div>
                            <div className="caption-5 text-inkMuted">
                              {fd.days_elapsed ?? 'N/A'}d elapsed / {fd.days_remaining ?? 'N/A'}d left
                            </div>
                          </td>
                          <td className="py-3 space-y-1">
                            <span className={`inline-block px-2 py-0.5 rounded border caption-5 ${tierBadgeClass(fd.data_quality)}`}>
                              {fd.data_quality || 'UNKNOWN'}
                            </span>
                            {fd.data_quality_reason && (
                              <div className="caption-5 font-sans text-inkMuted max-w-xs">{fd.data_quality_reason}</div>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                  </table>
                </div>
              </>
            )}
          </section>

          {/* 5. Account Breakdown */}
          <section {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-6 space-y-4">
            <h2 className="title-2 text-inkPrimary">AWS account breakdown</h2>
            {!acct || !acct.available || !(acct.accounts || []).length ? (
              <EmptyStateCard
                title="Multi-account breakdown unavailable"
                message="The current dataset has no distinct line_item_usage_account_id records. When multi-account CUR 2.0 rows are present, spend and tag coverage are isolated per AWS account."
              />
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {acct.accounts.map((a) => (
                  <article key={a.account_id} className="rounded-xl bg-inset border border-line p-4 space-y-3 font-mono caption-4">
                    <div className="flex items-center justify-between">
                      <span className="title-4 text-navyDeep">Account {a.account_id}</span>
                      <span className="px-2 py-0.5 rounded bg-card border border-line caption-5 text-inkSecondary">
                        {formatPct(a.tag_coverage_pct)} tagged
                      </span>
                    </div>
                    <div className="text-inkSecondary">
                      Total: {formatCurrency(a.total_spend)} · Unassigned: {formatCurrency(a.unassigned_spend)} · Credits: {formatCurrency(a.credits_total)}
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <div className="caption-5 text-inkMuted mb-1">Projects</div>
                        {(a.projects || []).map((pr) => (
                          <div key={pr.project_id}>{pr.project_id}: {formatCurrency(pr.spend)}</div>
                        ))}
                      </div>
                      <div>
                        <div className="caption-5 text-inkMuted mb-1">Services</div>
                        {(a.services || []).slice(0, 4).map((sv) => (
                          <div key={sv.service}>{sv.service}: {formatCurrency(sv.spend)}</div>
                        ))}
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}

import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  getAnomalies,
  getProjects,
  getRecommendations,
  updateRecommendationStatus,
} from '../api/client';
import {
  ApiErrorBanner,
  EmptyStateCard,
  LoadingCard,
  ViewerReadOnlyBanner,
} from '../components/StatusFeedback';
import { useAuth } from '../context/AuthContext';
import { cardMotionProps } from '../utils/cardMotion';
import { formatCurrency, formatPct, formatTimestamp, tierBadgeClass } from '../utils/formatters';

function toErrorObj(err) {
  if (!err || err.isAborted) return null;
  return { status: err.status || 0, code: err.code || 'API_ERROR', message: err.message };
}

export default function IntelligencePage() {
  const { auth, isFinOps } = useAuth();
  const [loading, setLoading] = useState(true);
  const [anomError, setAnomError] = useState(null);
  const [recError, setRecError] = useState(null);
  const [forecastError, setForecastError] = useState(null);
  const [anomData, setAnomData] = useState({ current: {}, history: [] });
  const [recs, setRecs] = useState([]);
  const [forecastComp, setForecastComp] = useState(null);
  const [meta, setMeta] = useState({ asOf: '', billingPeriod: '', runId: '' });

  const [recFilter, setRecFilter] = useState('ALL');
  const [notesById, setNotesById] = useState({});
  const [updatingRecId, setUpdatingRecId] = useState('');
  const [actionBanner, setActionBanner] = useState({ text: '', isError: false });

  const reqSeqRef = useRef(0);

  const loadData = useCallback(async (signal) => {
    const seq = ++reqSeqRef.current;
    setLoading(true);

    const [anomOutcome, recOutcome, projOutcome] = await Promise.allSettled([
      getAnomalies(auth.token, { signal }),
      getRecommendations(auth.token, { signal }),
      getProjects(auth.token, { signal }),
    ]);
    if (seq !== reqSeqRef.current || signal?.aborted) return;

    if (anomOutcome.status === 'fulfilled') {
      setAnomData(anomOutcome.value);
      setAnomError(null);
    } else if (!anomOutcome.reason?.isAborted) {
      setAnomError(toErrorObj(anomOutcome.reason));
    }

    if (recOutcome.status === 'fulfilled') {
      setRecs(recOutcome.value.recommendations || []);
      setRecError(null);
    } else if (!recOutcome.reason?.isAborted) {
      setRecError(toErrorObj(recOutcome.reason));
    }

    if (projOutcome.status === 'fulfilled') {
      const projRes = projOutcome.value;
      setForecastComp(projRes.forecast_comparison || null);
      setMeta({
        asOf: projRes.as_of || '',
        billingPeriod: projRes.billing_period || '',
        runId: projRes.run_id || '',
      });
      setForecastError(null);
    } else if (!projOutcome.reason?.isAborted) {
      setForecastError(toErrorObj(projOutcome.reason));
    }

    setLoading(false);
  }, [auth.token]);

  useEffect(() => {
    const controller = new AbortController();
    loadData(controller.signal);
    return () => controller.abort();
  }, [loadData]);

  async function handleRecAction(recId, nextStatus) {
    if (!isFinOps) {
      setActionBanner({
        text: 'Viewer role is read-only. Recommendation updates require FinOps permission.',
        isError: true,
      });
      return;
    }
    setUpdatingRecId(recId);
    setActionBanner({ text: '', isError: false });
    try {
      const updated = await updateRecommendationStatus(
        auth.token,
        recId,
        nextStatus,
        notesById[recId] || ''
      );
      const refreshed = await getRecommendations(auth.token);
      setRecs(refreshed.recommendations || []);
      setRecError(null);
      setActionBanner({
        text: `Recommendation ${updated.recommendation_id} updated to ${updated.status} and confirmed by backend.`,
        isError: false,
      });
    } catch (err) {
      setActionBanner({
        text: err?.message || 'Failed to update recommendation status.',
        isError: true,
      });
    } finally {
      setUpdatingRecId('');
    }
  }

  const currentAnom = anomData.current || {};
  const currentFindings = currentAnom.anomalies || [];
  const historyFindings = anomData.history || [];
  const filteredRecs = recs.filter((r) => recFilter === 'ALL' || r.status === recFilter);
  const anyConnected = !anomError || !recError || !forecastError;

  return (
    <div className="pt-32 pb-20 px-4 sm:px-6 max-w-6xl mx-auto space-y-10">
      <header className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
        <div className="max-w-[700px] space-y-3">
          <nav aria-label="Breadcrumb" className="caption-3 text-inkMuted flex items-center gap-2">
            <Link to="/" className="hover:text-inkPrimary transition-colors duration-300">Overview</Link>
            <span>/</span>
            <span className="text-cobalt">Cost Intelligence</span>
          </nav>
          <h1 className="heading-2 text-inkPrimary">Anomalies, forecast backtests &amp; recommendations</h1>
          <p className="body-3 text-inkSecondary">
            Phase 4 intelligence outputs from backend analytics: statistical anomaly findings separated from budget breaches, chronological forecast evaluation, and FinOps recommendations lifecycle.
          </p>
          {meta.billingPeriod && (
            <p className="caption-2 font-mono text-inkMuted">
              Period {meta.billingPeriod} · As of {meta.asOf} · Run {meta.runId}
            </p>
          )}
        </div>

        <button type="button" onClick={() => loadData()} disabled={loading} className="btn-secondary button-sm self-start">
          {loading ? 'Refreshing...' : 'Refresh intelligence'}
        </button>
      </header>

      <ViewerReadOnlyBanner isFinOps={isFinOps} apiConnected={!loading && anyConnected} />

      {actionBanner.text && (
        <div
          role="status"
          aria-live="polite"
          className={`rounded-xl border px-4 py-3 caption-1 ${
            actionBanner.isError
              ? 'bg-critBg border-critBorder text-critText'
              : 'bg-calmBg border-calmBorder text-calmText'
          }`}
        >
          {actionBanner.text}
        </div>
      )}

      {loading ? (
        <LoadingCard message="Loading anomaly detection, forecast comparison, and recommendations..." />
      ) : (
        <>
          {/* 1. Cost Anomaly Detection */}
          <section {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-6 space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="title-2 text-inkPrimary">Cost anomaly detection</h2>
                <p className="caption-2 text-inkSecondary">
                  {currentAnom.summary || 'Evaluates project, service, and account daily spend against prior baseline windows.'}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2 font-mono caption-5">
                <span className="px-2.5 py-1 rounded bg-inset border border-line text-navyDeep">
                  Target: {currentAnom.target_date || meta.asOf || 'N/A'}
                </span>
                <span className="px-2.5 py-1 rounded bg-inset border border-line text-inkSecondary">
                  Cooldown suppressed: {currentAnom.suppressed_by_cooldown ?? 0}
                </span>
                <span className="px-2.5 py-1 rounded bg-inset border border-line text-inkSecondary">
                  &lt;7d skipped: {currentAnom.skipped_insufficient_baseline ?? 0}
                </span>
                <span className="px-2.5 py-1 rounded bg-inset border border-line text-inkSecondary">
                  Recurring filtered: {currentAnom.recurring_patterns_filtered ?? 0}
                </span>
              </div>
            </div>

            <ApiErrorBanner error={anomError} onRetry={() => loadData()} />

            {!anomError && (
              <>
                {currentAnom.enabled === false ? (
                  <EmptyStateCard
                    title="Cost intelligence disabled"
                    message="ENABLE_COST_INTELLIGENCE is false for the latest backend run."
                  />
                ) : currentFindings.length === 0 ? (
                  <EmptyStateCard
                    title="No active anomalies on target date"
                    message={currentAnom.summary || 'All evaluated entities fell within expected baseline ranges.'}
                  />
                ) : (
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                    {currentFindings.map((a) => (
                      <article key={a.anomaly_id} className="rounded-xl bg-inset border border-lineStrong p-4 space-y-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="title-4 font-mono text-navyDeep">
                            {a.scope}:{a.entity_id} ({a.date})
                          </span>
                          <div className="flex items-center gap-2">
                            <span className={`px-2 py-0.5 rounded border caption-5 font-mono ${tierBadgeClass(a.severity)}`}>
                              {a.severity}
                            </span>
                            <span className="px-2 py-0.5 rounded bg-card border border-line caption-5 font-mono text-inkSecondary">
                              {a.notified ? 'Notified' : 'Suppressed / Log only'}
                            </span>
                          </div>
                        </div>
                        <p className="body-6 text-inkPrimary">{a.what_changed}</p>
                        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 font-mono caption-5 text-inkSecondary">
                          <div>Observed: <span className="text-navyDeep">{formatCurrency(a.observed_spend)}</span></div>
                          <div>Median: <span className="text-navyDeep">{formatCurrency(a.baseline_median)}</span></div>
                          <div>Delta: <span className="text-critText">{formatCurrency(a.delta_amount, { signed: true })}</span></div>
                          <div>Z-score: <span className="text-navyDeep">{a.z_score ?? 'N/A'}</span></div>
                        </div>
                        <div className="caption-2 text-inkSecondary space-y-1">
                          <div><strong>Why flagged:</strong> {a.why_flagged}</div>
                          <div><strong>Investigation:</strong> {a.suggested_investigation}</div>
                        </div>
                      </article>
                    ))}
                  </div>
                )}

                <div className="pt-2 border-t border-line space-y-3">
                  <h3 className="title-4 text-inkPrimary">Anomaly history ({historyFindings.length})</h3>
                  {historyFindings.length === 0 ? (
                    <p className="caption-2 text-inkMuted">No historical anomalies persisted yet.</p>
                  ) : (
                    <div>
                      <div className="md:hidden caption-5 font-mono text-inkMuted mb-1.5 flex items-center justify-between">
                        <span>Swipe horizontally for Delta &amp; Notified columns</span>
                        <span aria-hidden="true" className="shrink-0">&larr; &rarr;</span>
                      </div>
                      <div className="overflow-x-auto pb-1">
                        <table className="w-full min-w-[560px] text-left border-collapse font-mono caption-4">
                        <thead>
                          <tr className="border-b border-line text-inkMuted">
                            <th className="py-2 pr-3">Date</th>
                            <th className="py-2 pr-3">Entity</th>
                            <th className="py-2 pr-3">Severity</th>
                            <th className="py-2 pr-3">Observed vs Median</th>
                            <th className="py-2 pr-3">Delta</th>
                            <th className="py-2 text-right">Notified</th>
                          </tr>
                        </thead>
                        <tbody>
                          {historyFindings.slice().reverse().map((h) => (
                            <tr key={`${h.anomaly_id}_${h.date}`} className="border-b border-line last:border-b-0">
                              <td className="py-2 pr-3">{h.date}</td>
                              <td className="py-2 pr-3 text-navyDeep">{h.scope}:{h.entity_id}</td>
                              <td className="py-2 pr-3">
                                <span className={`px-2 py-0.5 rounded border caption-5 ${tierBadgeClass(h.severity)}`}>{h.severity}</span>
                              </td>
                              <td className="py-2 pr-3">{formatCurrency(h.observed_spend)} / {formatCurrency(h.baseline_median)}</td>
                              <td className="py-2 pr-3">{formatCurrency(h.delta_amount, { signed: true })} ({formatPct(h.pct_deviation, { signed: true })})</td>
                              <td className="py-2 text-right">{h.notified ? 'Yes' : 'Suppressed'}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      </div>
                    </div>
                  )}
                </div>
              </>
            )}
          </section>

          {/* 2. Forecast Model Comparison */}
          <section {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="title-2 text-inkPrimary">Forecast model comparison</h2>
                <p className="caption-2 text-inkSecondary">
                  {forecastComp?.selection_reason || 'Evaluates linear run-rate against candidate time-series baselines.'}
                </p>
              </div>
              {forecastComp && (
                <div className="flex flex-wrap items-center gap-2 font-mono caption-5">
                  <span className="px-2.5 py-1 rounded bg-navyMid text-white">
                    Deployed: {forecastComp.deployed_model}
                  </span>
                  <span className="px-2.5 py-1 rounded bg-inset border border-line text-inkSecondary">
                    Baseline: {forecastComp.baseline_model}
                  </span>
                  <span className="px-2.5 py-1 rounded bg-inset border border-line text-inkSecondary">
                    Improvement justified: {forecastComp.improvement_justified ? 'Yes' : 'No'}
                  </span>
                </div>
              )}
            </div>

            <ApiErrorBanner error={forecastError} onRetry={() => loadData()} />

            {!forecastError && (!forecastComp || !forecastComp.models || !Object.keys(forecastComp.models).length) ? (
              <EmptyStateCard
                title="No forecast model metrics available"
                message="Insufficient multi-month usage records to compute comparative backtesting."
              />
            ) : !forecastError && forecastComp ? (
              <>
                <div className="md:hidden space-y-3 font-mono">
                  {Object.entries(forecastComp.models).map(([name, m]) => {
                    const isDeployed = name === forecastComp.deployed_model;
                    return (
                      <article key={name} className="rounded-xl bg-inset/50 border border-line p-3.5 space-y-2">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-navyDeep font-semibold">{name}</span>
                          {isDeployed && (
                            <span className="px-1.5 py-0.5 rounded bg-calmBg border border-calmBorder caption-5 text-calmText">
                              deployed
                            </span>
                          )}
                        </div>
                        <div className="grid grid-cols-2 gap-2 caption-5">
                          <div><span className="text-inkMuted block">Backtest Pts</span><span>{m.points ?? 0}</span></div>
                          <div><span className="text-inkMuted block">Current Pred</span><span className="text-navyBright tabular-nums">{formatCurrency(m.current_period_forecast)}</span></div>
                          <div><span className="text-inkMuted block">MAE</span><span className="tabular-nums">{formatCurrency(m.mae)}</span></div>
                          <div><span className="text-inkMuted block">RMSE · MAPE</span><span className="tabular-nums">{formatCurrency(m.rmse)} · {formatPct(m.mape_pct)}</span></div>
                        </div>
                      </article>
                    );
                  })}
                </div>
                <div className="hidden md:block overflow-x-auto">
                  <table className="w-full text-left border-collapse font-mono caption-4">
                    <thead>
                      <tr className="border-b border-line text-inkMuted">
                        <th className="py-2.5 pr-3">Model</th>
                        <th className="py-2.5 pr-3">Backtest Pts</th>
                        <th className="py-2.5 pr-3">MAE</th>
                        <th className="py-2.5 pr-3">RMSE</th>
                        <th className="py-2.5 pr-3">MAPE</th>
                        <th className="py-2.5 text-right">Current Period Pred</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(forecastComp.models).map(([name, m]) => {
                        const isDeployed = name === forecastComp.deployed_model;
                        return (
                          <tr key={name} className="border-b border-line last:border-b-0">
                            <td className="py-2.5 pr-3 text-navyDeep">
                              {name}{' '}
                              {isDeployed && (
                                <span className="ml-1 px-1.5 py-0.5 rounded bg-calmBg border border-calmBorder caption-5 text-calmText">
                                  deployed
                                </span>
                              )}
                            </td>
                            <td className="py-2.5 pr-3">{m.points ?? 0}</td>
                            <td className="py-2.5 pr-3">{formatCurrency(m.mae)}</td>
                            <td className="py-2.5 pr-3">{formatCurrency(m.rmse)}</td>
                            <td className="py-2.5 pr-3">{formatPct(m.mape_pct)}</td>
                            <td className="py-2.5 text-right text-navyBright">{formatCurrency(m.current_period_forecast)}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                {(forecastComp.checkpoints || []).length > 0 && (
                  <div className="pt-2 border-t border-line space-y-2">
                    <h3 className="title-4 text-inkPrimary">Common evaluation checkpoints ({forecastComp.checkpoints.length})</h3>
                    <div className="md:hidden caption-5 font-mono text-inkMuted flex items-center justify-between">
                      <span>Swipe horizontally for Actual &amp; Error columns</span>
                      <span aria-hidden="true" className="shrink-0">&larr; &rarr;</span>
                    </div>
                    <div className="overflow-x-auto pb-1">
                      <table className="w-full min-w-[460px] text-left border-collapse font-mono caption-5">
                        <thead>
                          <tr className="border-b border-line text-inkMuted">
                            <th className="py-1.5 pr-3">Model</th>
                            <th className="py-1.5 pr-3">Cutoff</th>
                            <th className="py-1.5 pr-3">Predicted</th>
                            <th className="py-1.5 pr-3">Actual</th>
                            <th className="py-1.5 text-right">Abs Error</th>
                          </tr>
                        </thead>
                        <tbody>
                          {forecastComp.checkpoints.map((cp, idx) => (
                            <tr key={`${cp.model}_${cp.cutoff_date}_${idx}`} className="border-b border-line last:border-b-0">
                              <td className="py-1.5 pr-3">{cp.model}</td>
                              <td className="py-1.5 pr-3">{cp.cutoff_date}</td>
                              <td className="py-1.5 pr-3">{formatCurrency(cp.predicted_total)}</td>
                              <td className="py-1.5 pr-3">{formatCurrency(cp.actual_total)}</td>
                              <td className="py-1.5 text-right">{formatCurrency(cp.absolute_error)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </>
            ) : null}
          </section>

          {/* 3. Optimization Recommendations */}
          <section {...cardMotionProps} className="cloud-hover-card bg-card border border-lineStrong rounded-2xl p-6 space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="title-2 text-inkPrimary">Optimization recommendations ({filteredRecs.length})</h2>
                <p className="caption-2 text-inkSecondary">
                  Evidence-backed FinOps review prompts. Potential impact numbers reflect spend visibility / exposure only, never guaranteed savings.
                </p>
              </div>
              <div role="tablist" aria-label="Filter recommendations by status" className="flex flex-wrap items-center gap-1.5">
                {['ALL', 'OPEN', 'ACKNOWLEDGED', 'DISMISSED'].map((st) => (
                  <button
                    key={st}
                    type="button"
                    role="tab"
                    aria-selected={recFilter === st}
                    onClick={() => setRecFilter(st)}
                    className={`px-3 py-1.5 rounded-lg caption-4 font-mono ${
                      recFilter === st ? 'bg-navyMid text-white' : 'bg-inset text-inkSecondary hover:text-inkPrimary'
                    }`}
                  >
                    {st}
                  </button>
                ))}
              </div>
            </div>

            <ApiErrorBanner error={recError} onRetry={() => loadData()} />

            {!recError && filteredRecs.length === 0 ? (
              <EmptyStateCard
                title="No recommendations in this view"
                message="No optimization recommendations match the selected lifecycle filter."
              />
            ) : !recError ? (
              <div className="space-y-4">
                {filteredRecs.map((r) => {
                  const impact = r.potential_impact || {};
                  const busy = updatingRecId === r.recommendation_id;
                  return (
                    <article key={r.recommendation_id} className="rounded-2xl bg-inset border border-line p-5 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="title-4 font-mono text-navyDeep">{r.category}</span>
                          <span className="px-2 py-0.5 rounded bg-card border border-line caption-5 font-mono text-inkSecondary">
                            {r.project_id || 'N/A'}{r.service ? ` · ${r.service}` : ''}{r.account_id ? ` · acct ${r.account_id}` : ''}
                          </span>
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="px-2 py-0.5 rounded bg-card border border-line caption-5 font-mono text-inkSecondary">
                            Confidence: {r.confidence}
                          </span>
                          <span className={`px-2.5 py-0.5 rounded border caption-5 font-mono ${tierBadgeClass(r.status)}`}>
                            {r.status}
                          </span>
                        </div>
                      </div>

                      <div className="space-y-1 body-6 text-inkPrimary">
                        <div>{r.what_changed}</div>
                        <div className="caption-2 text-inkSecondary"><strong>Reason:</strong> {r.reason}</div>
                        <div className="caption-2 text-inkSecondary"><strong>Why flagged:</strong> {r.why_flagged}</div>
                        <div className="caption-2 text-inkSecondary"><strong>Where / Evidence:</strong> {r.where}</div>
                      </div>

                      <div className="rounded-xl bg-card border border-line p-3 space-y-1 caption-4">
                        <div className="font-mono text-navyDeep">
                          Potential impact ({impact.type || 'visibility'}): {formatCurrency(impact.amount)}
                          <span className="ml-2 caption-5 font-sans text-inkMuted">(exposure only — not guaranteed savings)</span>
                        </div>
                        {impact.note && <div className="caption-5 text-inkSecondary">{impact.note}</div>}
                        <div className="caption-2 text-inkPrimary pt-1">
                          <strong>Suggested next action:</strong> {r.suggested_next_action}
                        </div>
                      </div>

                      {r.status_updated_at && (
                        <div className="caption-5 font-mono text-inkMuted">
                          Last updated by {r.status_updated_by || 'FinOps'} at {formatTimestamp(r.status_updated_at)}
                          {r.status_note ? ` — "${r.status_note}"` : ''}
                        </div>
                      )}

                      {isFinOps && (
                        <div className="flex flex-wrap items-center gap-2 pt-1">
                          <input
                            type="text"
                            aria-label={`Optional status note for ${r.recommendation_id}`}
                            value={notesById[r.recommendation_id] ?? ''}
                            onChange={(e) =>
                              setNotesById((prev) => ({ ...prev, [r.recommendation_id]: e.target.value }))
                            }
                            placeholder="Optional FinOps review note"
                            disabled={busy}
                            className="flex-1 min-w-[200px] rounded-lg bg-card border border-lineStrong px-3 py-1.5 caption-4 text-inkPrimary placeholder:text-inkMuted"
                          />
                          <button
                            type="button"
                            disabled={busy || r.status === 'ACKNOWLEDGED'}
                            onClick={() => handleRecAction(r.recommendation_id, 'ACKNOWLEDGED')}
                            className="btn-secondary button-xsm disabled:opacity-45"
                          >
                            {busy ? 'Saving...' : 'Acknowledge'}
                          </button>
                          <button
                            type="button"
                            disabled={busy || r.status === 'DISMISSED'}
                            onClick={() => handleRecAction(r.recommendation_id, 'DISMISSED')}
                            className="btn-secondary button-xsm disabled:opacity-45"
                          >
                            Dismiss
                          </button>
                          <button
                            type="button"
                            disabled={busy || r.status === 'OPEN'}
                            onClick={() => handleRecAction(r.recommendation_id, 'OPEN')}
                            className="btn-secondary button-xsm disabled:opacity-45"
                          >
                            Reopen
                          </button>
                        </div>
                      )}
                    </article>
                  );
                })}
              </div>
            ) : null}
          </section>
        </>
      )}
    </div>
  );
}

import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { getBudgets, getProjects, runCheck, updateBudget } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { cardMotionProps } from '../utils/cardMotion';
import { formatBudget, formatCurrency, formatTimestamp, tierBadgeClass } from '../utils/formatters';
import {
  ADMIN_TIER_FILTERS,
  countActiveBreaches,
  filterAdminProjects,
  mapAdminProjectRow,
} from '../utils/projectMappers';

export default function AdminPage() {
  const { auth, isFinOps, logout } = useAuth();
  const activeToken = auth.token;

  const [apiConnected, setApiConnected] = useState(false);
  const [loading, setLoading] = useState(true);
  const [apiError, setApiError] = useState(null);
  const [asOf, setAsOf] = useState('');
  const [billingPeriod, setBillingPeriod] = useState('');
  const [projects, setProjects] = useState([]);
  const [budgetHistory, setBudgetHistory] = useState([]);
  const [untaggedDrivers, setUntaggedDrivers] = useState([]);
  const [unassignedSpend, setUnassignedSpend] = useState(0);
  const [filterTier, setFilterTier] = useState('ALL');
  const [search, setSearch] = useState('');
  const [banner, setBanner] = useState({ text: '', isError: false });

  const [editTag, setEditTag] = useState('');
  const [owner, setOwner] = useState('');
  const [budget, setBudget] = useState('');
  const [watch, setWatch] = useState(50);
  const [warn, setWarn] = useState(80);
  const [crit, setCrit] = useState(100);
  const [formError, setFormError] = useState('');
  const [saving, setSaving] = useState(false);
  const [runningCheck, setRunningCheck] = useState(false);

  const reqSeqRef = useRef(0);
  const bannerTimerRef = useRef(null);

  const showBanner = useCallback((text, isError = false) => {
    if (bannerTimerRef.current) clearTimeout(bannerTimerRef.current);
    setBanner({ text, isError });
    bannerTimerRef.current = setTimeout(() => {
      setBanner({ text: '', isError: false });
      bannerTimerRef.current = null;
    }, 4500);
  }, []);

  useEffect(() => {
    return () => {
      if (bannerTimerRef.current) clearTimeout(bannerTimerRef.current);
    };
  }, []);

  const resetForm = useCallback(() => {
    setEditTag('');
    setOwner('');
    setBudget('');
    setWatch(50);
    setWarn(80);
    setCrit(100);
    setFormError('');
  }, []);

  const fetchLive = useCallback(async (signal) => {
    const seq = ++reqSeqRef.current;
    setLoading(true);
    try {
      const [projData, budData] = await Promise.all([
        getProjects(activeToken, { signal }),
        getBudgets(activeToken, { signal }),
      ]);
      if (seq !== reqSeqRef.current) return;

      const rulesById = Object.fromEntries(
        (budData.budgets || []).map((b) => [b.project_id, b])
      );
      const mapped = (projData.projects || []).map((p) =>
        mapAdminProjectRow(p, rulesById[p.project_id] || {})
      );

      setProjects(mapped);
      setBudgetHistory([...(budData.history || [])].reverse());
      setAsOf(projData.as_of || '');
      setBillingPeriod(projData.billing_period || '');

      const u = projData.unassigned || {};
      setUnassignedSpend(Number(u.spend || 0));
      setUntaggedDrivers(
        (u.top_drivers || []).map((d, idx) => ({
          id: `unassigned_${idx + 1}`,
          resource: `Untagged ${d.service}`,
          service: d.service,
          cost: Number(d.amount || 0),
        }))
      );

      setApiConnected(true);
      setApiError(null);
    } catch (err) {
      if (err?.isAborted || seq !== reqSeqRef.current) return;
      setApiConnected(false);
      setProjects([]);
      setUntaggedDrivers([]);
      setUnassignedSpend(0);
      setApiError({
        status: err?.status || 0,
        code: err?.code || 'API_ERROR',
        message: err?.message || 'Unable to load backend project data.',
      });
    } finally {
      if (seq === reqSeqRef.current) setLoading(false);
    }
  }, [activeToken]);

  useEffect(() => {
    resetForm();
    const controller = new AbortController();
    fetchLive(controller.signal);
    return () => controller.abort();
  }, [fetchLive, resetForm]);

  const breachCount = countActiveBreaches(projects);
  const totalBudgetCap = projects.reduce((acc, p) => acc + Number(p.budget || 0), 0);
  const filtered = filterAdminProjects(projects, filterTier, search);
  const isEditing = Boolean(editTag);

  function handleEdit(p) {
    if (!p) return;
    setEditTag(p.tag);
    setOwner(p.owner);
    setBudget(p.budget !== null ? String(p.budget) : '');
    setWatch(p.watch);
    setWarn(p.warn);
    setCrit(p.crit);
    setFormError('');
  }

  async function handleRunCheck() {
    if (!isFinOps) {
      showBanner('Viewer role is read-only. Switch to FinOps to run checks.', true);
      return;
    }
    setRunningCheck(true);
    try {
      const data = await runCheck(activeToken, asOf);
      await fetchLive();
      showBanner(
        `Check complete (${data.as_of}): ${data.metrics.alerts_sent} sent, ${data.metrics.suppressed} suppressed.`
      );
    } catch (err) {
      showBanner(err?.message || 'Failed to run budget check.', true);
    } finally {
      setRunningCheck(false);
    }
  }

  async function handleSubmit(e) {
    e.preventDefault();
    if (!apiConnected) {
      setFormError('Backend API is disconnected. Retry loading live data first.');
      return;
    }
    if (!isEditing) {
      setFormError('Select Edit on an existing project row before saving.');
      return;
    }
    if (!isFinOps) {
      setFormError('Read-only Viewer token cannot modify budgets (HTTP 403).');
      return;
    }

    const cleanOwner = owner.trim();
    const numBudget = Number(budget);

    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanOwner)) {
      setFormError('Enter a valid owner email address.');
      return;
    }
    if (!Number.isFinite(numBudget) || numBudget <= 0) {
      setFormError('Enter a positive monthly budget greater than $0.');
      return;
    }
    if (!(0 < watch && watch < warn && warn < crit)) {
      setFormError('Thresholds must be strictly ascending (0 < Watch < Warn < Crit).');
      return;
    }

    setFormError('');
    setSaving(true);
    try {
      const updated = await updateBudget(activeToken, editTag, {
        monthly_budget: numBudget,
        owner_email: cleanOwner,
        thresholds: [watch, warn, crit],
      });
      await fetchLive();
      resetForm();
      showBanner(
        `Saved ${updated.project_id} budget (${formatBudget(updated.monthly_budget)}) and refreshed from backend.`
      );
    } catch (err) {
      setFormError(err?.message || 'Failed to update budget rule.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="pt-32 pb-20 px-4 sm:px-6 max-w-6xl mx-auto space-y-10">
      <header className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
        <div className="max-w-[680px] space-y-3">
          <nav aria-label="Breadcrumb" className="caption-3 text-inkMuted flex items-center gap-2">
            <Link to="/" className="hover:text-inkPrimary transition-colors duration-300">Overview</Link>
            <span>/</span>
            <span className="text-cobalt">Admin console</span>
          </nav>
          <h1 className="heading-2 text-inkPrimary">Project budget configuration</h1>
          {billingPeriod && (
            <p className="caption-2 font-mono text-inkSecondary">
              Active period: {billingPeriod} · As of {asOf}
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center gap-2 px-3 py-2 rounded-xl bg-card border border-line caption-4 font-mono text-navyDeep">
            <span className={`w-2 h-2 rounded-full ${apiConnected ? 'bg-calmText' : 'bg-critText'}`} />
            <span>
              {apiConnected
                ? `${auth.email || 'Connected'} (${isFinOps ? 'FinOps' : 'Viewer'})`
                : 'API Disconnected'}
            </span>
          </div>
          <Link to="/login" className="btn-secondary button-sm">
            {auth.signedIn ? 'Switch user' : 'Sign in'}
          </Link>
          {auth.signedIn && (
            <button type="button" onClick={logout} className="btn-secondary button-sm">
              Sign out
            </button>
          )}
          <input
            type="date"
            aria-label="Evaluation date"
            value={asOf}
            onChange={(e) => setAsOf(e.target.value)}
            className="rounded-xl bg-card border border-line px-3 py-2 caption-4 font-mono text-navyDeep"
          />
          <button
            type="button"
            disabled={!apiConnected || !isFinOps || runningCheck}
            onClick={handleRunCheck}
            className="btn-primary button-sm disabled:opacity-45"
          >
            {runningCheck ? 'Running...' : 'Run check'}
          </button>
        </div>
      </header>

      {apiError && (
        <div
          role="alert"
          className="rounded-2xl bg-critBg border border-critBorder p-4 flex flex-wrap items-center justify-between gap-3"
        >
          <div className="space-y-1">
            <div className="title-4 text-critText">
              Backend connection error ({apiError.code}{apiError.status ? ` · HTTP ${apiError.status}` : ''})
            </div>
            <p className="caption-2 text-critText">{apiError.message}</p>
          </div>
          <div className="flex items-center gap-2">
            {apiError.status === 401 && (
              <Link to="/login" className="btn-secondary button-sm">Sign in again</Link>
            )}
            <button type="button" onClick={() => fetchLive()} className="btn-primary button-sm">
              Retry connection
            </button>
          </div>
        </div>
      )}

      {!isFinOps && apiConnected && (
        <div
          role="status"
          className="rounded-xl bg-inset border border-lineStrong px-4 py-3 caption-2 text-inkSecondary"
        >
          Signed in as <strong className="text-navyDeep">Viewer (read-only)</strong>. Modifying budgets and running manual checks are disabled and rejected with HTTP 403 by the backend.
        </div>
      )}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4 font-mono">
        <div {...cardMotionProps} className="cloud-hover-card min-w-0 bg-card border border-line rounded-2xl p-4 sm:p-5 space-y-1">
          <div className="caption-4 text-inkMuted">Tracked Projects</div>
          <div className="text-xl leading-7 sm:text-[1.875rem] sm:leading-9 font-semibold tracking-tight tabular-nums text-navyDeep">
            {apiConnected ? projects.length : '--'}
          </div>
          <div className="caption-5 text-inkSecondary">Configured via user:Project</div>
        </div>
        <div {...cardMotionProps} className="cloud-hover-card min-w-0 bg-card border border-line rounded-2xl p-4 sm:p-5 space-y-1">
          <div className="caption-4 text-inkMuted">Active Breaches</div>
          <div className="text-xl leading-7 sm:text-[1.875rem] sm:leading-9 font-semibold tracking-tight tabular-nums text-critText">
            {apiConnected ? breachCount : '--'}
          </div>
          <div className="caption-5 text-critText">CRIT, FORECAST_CRIT, or WARN</div>
        </div>
        <div {...cardMotionProps} className="cloud-hover-card min-w-0 bg-card border border-line rounded-2xl p-4 sm:p-5 space-y-1">
          <div className="caption-4 text-inkMuted">Monthly Budget Cap</div>
          <div className="text-xl leading-7 sm:text-[1.875rem] sm:leading-9 font-semibold tracking-tight tabular-nums text-navyBright">
            {apiConnected ? formatBudget(totalBudgetCap) : '--'}
          </div>
          <div className="caption-5 text-inkSecondary">Across live backend rules</div>
        </div>
        <div {...cardMotionProps} className="cloud-hover-card min-w-0 bg-card border border-line rounded-2xl p-4 sm:p-5 space-y-1">
          <div className="caption-4 text-inkMuted">Unassigned Spend</div>
          <div className="text-xl leading-7 sm:text-[1.875rem] sm:leading-9 font-semibold tracking-tight tabular-nums text-warnText">
            {apiConnected ? formatCurrency(unassignedSpend) : '--'}
          </div>
          <div className="caption-5 text-inkSecondary">Untagged / unbudgeted</div>
        </div>
      </div>

      {banner.text && (
        <div
          role="status"
          aria-live="polite"
          className={`rounded-xl border px-4 py-3 caption-1 ${
            banner.isError
              ? 'bg-critBg border-critBorder text-critText'
              : 'bg-calmBg border-calmBorder text-calmText'
          }`}
        >
          {banner.text}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <section {...cardMotionProps} className="cloud-hover-card lg:col-span-8 bg-card border border-line rounded-2xl p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label="Filter projects by tier">
              {ADMIN_TIER_FILTERS.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  role="tab"
                  aria-selected={filterTier === t.id}
                  onClick={() => setFilterTier(t.id)}
                  className={`px-3 py-1.5 rounded-lg caption-4 font-mono ${
                    filterTier === t.id ? 'bg-navyMid text-white' : 'bg-inset text-inkSecondary hover:text-inkPrimary'
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>

            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search project or owner"
              aria-label="Search project or owner"
              className="rounded-lg bg-subtle border border-lineStrong px-3 py-1.5 caption-2 text-inkPrimary placeholder:text-inkMuted focus-visible:outline-2 focus-visible:outline-cobalt w-full sm:w-56"
            />
          </div>

          {/* Compact mobile cards prevent hidden Tier / Driver / Edit columns on narrow screens */}
          <div className="md:hidden space-y-3 font-mono">
            {loading ? (
              <div className="py-6 text-center caption-2 text-inkMuted">
                Loading live project spend and budgets...
              </div>
            ) : !apiConnected ? (
              <div className="py-6 text-center caption-2 text-critText">
                Live project data unavailable while backend API is disconnected.
              </div>
            ) : filtered.length === 0 ? (
              <div className="py-6 text-center caption-2 text-inkMuted">
                No project rules match the current filter.
              </div>
            ) : (
              filtered.map((p) => {
                const rowEditing = p.tag === editTag;
                return (
                  <article
                    key={p.tag}
                    className={`rounded-xl border border-line p-3.5 space-y-2.5 ${rowEditing ? 'bg-inset/70 border-lineStrong' : 'bg-inset/40'}`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="text-navyDeep font-semibold truncate">{p.tag}</div>
                        <div className="caption-5 text-inkMuted font-sans truncate">{p.owner}</div>
                      </div>
                      <span className={`shrink-0 px-2 py-0.5 rounded border caption-5 ${tierBadgeClass(p.effectiveTier)}`}>
                        {p.displayTier}
                      </span>
                    </div>
                    <div className="grid grid-cols-2 gap-2 caption-5">
                      <div>
                        <span className="text-inkMuted block">Budget</span>
                        <span className="text-navyDeep font-semibold tabular-nums">{formatBudget(p.budget)}</span>
                      </div>
                      <div>
                        <span className="text-inkMuted block">Spend / Forecast</span>
                        <span className="text-inkSecondary tabular-nums">
                          {formatCurrency(p.spend)} / {formatCurrency(p.forecast)}
                        </span>
                      </div>
                    </div>
                    <div className="flex items-center justify-between gap-2 pt-1 border-t border-line/70 caption-5">
                      <span className="text-navyBright truncate">Driver: {p.driver}</span>
                      <button
                        type="button"
                        onClick={() => handleEdit(p)}
                        className="btn-secondary button-xsm px-2.5 py-1 shrink-0"
                      >
                        {rowEditing ? 'Editing' : 'Edit'}
                      </button>
                    </div>
                  </article>
                );
              })
            )}
          </div>

          <div className="hidden md:block overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-line caption-4 text-inkMuted font-mono">
                  <th className="py-2.5 pr-3">Project</th>
                  <th className="py-2.5 pr-3">Budget</th>
                  <th className="py-2.5 pr-3">Spend / Forecast</th>
                  <th className="py-2.5 pr-3">Tier</th>
                  <th className="py-2.5 pr-3">Driver</th>
                  <th className="py-2.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="caption-2 font-mono">
                {loading ? (
                  <tr>
                    <td colSpan={6} className="py-6 text-center text-inkMuted">
                      Loading live project spend and budgets...
                    </td>
                  </tr>
                ) : !apiConnected ? (
                  <tr>
                    <td colSpan={6} className="py-6 text-center text-critText">
                      Live project data unavailable while backend API is disconnected.
                    </td>
                  </tr>
                ) : filtered.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-6 text-center text-inkMuted">
                      No project rules match the current filter.
                    </td>
                  </tr>
                ) : (
                  filtered.map((p) => {
                    const rowEditing = p.tag === editTag;
                    return (
                      <tr
                        key={p.tag}
                        className={`border-b border-line last:border-b-0 ${rowEditing ? 'bg-inset/60' : ''}`}
                      >
                        <td className="py-3 pr-3">
                          <div className="text-navyDeep font-semibold">{p.tag}</div>
                          <div className="caption-5 text-inkMuted font-sans">{p.owner}</div>
                        </td>
                        <td className="py-3 pr-3 text-navyDeep">{formatBudget(p.budget)}</td>
                        <td className="py-3 pr-3 text-inkSecondary">
                          {formatCurrency(p.spend)} / {formatCurrency(p.forecast)}
                        </td>
                        <td className="py-3 pr-3">
                          <span className={`px-2 py-0.5 rounded border caption-5 ${tierBadgeClass(p.effectiveTier)}`}>
                            {p.displayTier}
                          </span>
                        </td>
                        <td className="py-3 pr-3 text-navyBright">{p.driver}</td>
                        <td className="py-3 text-right">
                          <button
                            type="button"
                            onClick={() => handleEdit(p)}
                            className="btn-secondary button-xsm px-2 py-1"
                          >
                            {rowEditing ? 'Editing' : 'Edit'}
                          </button>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section {...cardMotionProps} className="cloud-hover-card lg:col-span-4 bg-card border border-line rounded-2xl p-6 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="title-2 text-inkPrimary">
              {isEditing ? `Edit ${editTag}` : 'Edit project budget'}
            </h2>
            {isEditing && (
              <button type="button" onClick={resetForm} className="caption-4 text-cobalt hover:underline">
                Cancel
              </button>
            )}
          </div>

          {!isEditing && (
            <p className="caption-2 text-inkSecondary rounded-lg bg-inset border border-line p-3">
              Select <strong>Edit</strong> on any existing project row to update its budget rule. Creating new project rules via UI is disabled until backend POST support is added.
            </p>
          )}

          <form onSubmit={handleSubmit} noValidate className="space-y-3">
            <div>
              <label htmlFor="admin-tag" className="block caption-3 text-inkPrimary mb-1">
                Project tag (user:Project)
              </label>
              <input
                id="admin-tag"
                type="text"
                value={editTag}
                readOnly
                disabled
                placeholder="Select a project row to edit"
                className="w-full rounded-lg bg-inset border border-lineStrong px-3 py-2 body-6 font-mono text-inkSecondary opacity-80 cursor-not-allowed"
              />
              {isEditing && (
                <p className="caption-5 text-inkMuted mt-1">
                  Existing project identifier cannot be modified on update.
                </p>
              )}
            </div>
            <div>
              <label htmlFor="admin-owner" className="block caption-3 text-inkPrimary mb-1">Owner email</label>
              <input
                id="admin-owner"
                type="email"
                value={owner}
                disabled={!isEditing || !isFinOps || saving}
                onChange={(e) => setOwner(e.target.value)}
                placeholder="owner@example.edu"
                className="w-full rounded-lg bg-subtle border border-lineStrong px-3 py-2 body-6 text-inkPrimary placeholder:text-inkMuted disabled:opacity-55"
              />
            </div>
            <div>
              <label htmlFor="admin-budget" className="block caption-3 text-inkPrimary mb-1">Monthly budget (USD)</label>
              <input
                id="admin-budget"
                type="number"
                min="0.01"
                step="0.01"
                value={budget}
                disabled={!isEditing || !isFinOps || saving}
                onChange={(e) => setBudget(e.target.value)}
                placeholder="500"
                className="w-full rounded-lg bg-subtle border border-lineStrong px-3 py-2 body-6 font-mono text-inkPrimary placeholder:text-inkMuted disabled:opacity-55"
              />
            </div>
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label htmlFor="admin-watch" className="block caption-5 text-inkMuted mb-1">Watch %</label>
                <input
                  id="admin-watch"
                  type="number"
                  value={watch}
                  disabled={!isEditing || !isFinOps || saving}
                  onChange={(e) => setWatch(Number(e.target.value))}
                  min="1"
                  max="90"
                  className="w-full rounded-lg bg-subtle border border-lineStrong px-2 py-1.5 caption-2 font-mono text-inkPrimary disabled:opacity-55"
                />
              </div>
              <div>
                <label htmlFor="admin-warn" className="block caption-5 text-inkMuted mb-1">Warn %</label>
                <input
                  id="admin-warn"
                  type="number"
                  value={warn}
                  disabled={!isEditing || !isFinOps || saving}
                  onChange={(e) => setWarn(Number(e.target.value))}
                  min="2"
                  max="99"
                  className="w-full rounded-lg bg-subtle border border-lineStrong px-2 py-1.5 caption-2 font-mono text-inkPrimary disabled:opacity-55"
                />
              </div>
              <div>
                <label htmlFor="admin-crit" className="block caption-5 text-inkMuted mb-1">Crit %</label>
                <input
                  id="admin-crit"
                  type="number"
                  value={crit}
                  disabled={!isEditing || !isFinOps || saving}
                  onChange={(e) => setCrit(Number(e.target.value))}
                  min="3"
                  max="500"
                  className="w-full rounded-lg bg-subtle border border-lineStrong px-2 py-1.5 caption-2 font-mono text-inkPrimary disabled:opacity-55"
                />
              </div>
            </div>
            <p role="status" aria-live="polite" className="caption-4 text-critText min-h-[16px]">
              {formError}
            </p>
            <button
              type="submit"
              disabled={!apiConnected || !isEditing || !isFinOps || saving}
              className="w-full btn-primary button-sm disabled:opacity-45"
            >
              {saving ? 'Saving to backend...' : 'Save budget rule'}
            </button>
          </form>
        </section>
      </div>

      <section {...cardMotionProps} className="cloud-hover-card bg-card border border-lineStrong rounded-2xl p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="title-2 text-inkPrimary">Unassigned spend visibility</h2>
            <p className="body-6 text-inkSecondary">
              Read-only view of CUR line items missing a tracked user:Project tag. Remediate tags directly in AWS Billing or IaC templates.
            </p>
          </div>
          <span className="px-3 py-1 rounded-lg bg-warnBg border border-warnBorder caption-3 font-mono text-warnText">
            {apiConnected ? `${formatCurrency(unassignedSpend)} unassigned` : 'Unavailable'}
          </span>
        </div>

        {!apiConnected ? (
          <p className="caption-2 text-inkMuted">Connect to the backend API to view untagged service drivers.</p>
        ) : untaggedDrivers.length === 0 ? (
          <p className="caption-2 text-inkMuted">No unassigned spend drivers recorded for this billing period.</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {untaggedDrivers.map((item) => (
              <div key={item.id} className="rounded-xl bg-inset border border-line p-4 space-y-1">
                <div className="title-4 text-inkPrimary">{item.resource}</div>
                <div className="caption-4 font-mono text-inkMuted">
                  {item.service} · {formatCurrency(item.cost)}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <section {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="title-2 text-inkPrimary">Budget change history</h2>
            <p className="body-6 text-inkSecondary">
              Audit log of budget and threshold edits recorded by the rule store (who, when, old, new).
            </p>
          </div>
          <span className="px-3 py-1 rounded-lg bg-inset border border-line caption-4 font-mono text-inkSecondary">
            {budgetHistory.length} {budgetHistory.length === 1 ? 'change' : 'changes'}
          </span>
        </div>

        {budgetHistory.length === 0 ? (
          <p className="caption-2 text-inkMuted">No budget edits recorded yet.</p>
        ) : (
          <div className="space-y-2.5 font-mono caption-4">
            {budgetHistory.map((h, idx) => (
              <div key={`${h.project_id}-${h.when}-${idx}`} className="rounded-xl bg-inset border border-line p-3.5 flex flex-wrap items-center justify-between gap-2">
                <div className="space-y-0.5">
                  <div className="text-navyDeep font-semibold">
                    {h.project_id} · updated by {h.who || 'unknown'}
                  </div>
                  <div className="caption-5 text-inkMuted">{formatTimestamp(h.when)}</div>
                </div>
                <div className="text-inkSecondary">
                  Budget: <span className="text-inkMuted">{formatBudget(h.old?.monthly_budget)}</span> &rarr;{' '}
                  <span className="text-navyDeep font-semibold">{formatBudget(h.new?.monthly_budget)}</span>
                  {h.old?.owner_email !== h.new?.owner_email && (
                    <span className="ml-2 text-inkMuted">
                      ({h.old?.owner_email} &rarr; {h.new?.owner_email})
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

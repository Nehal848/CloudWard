import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { cardMotionProps } from '../utils/cardMotion';

const FALLBACK_PROJECTS = [
  { tag: 'lab_ml', owner: 'priya.nair@lab.edu', budget: 500, spend: 412, forecast: 687, tier: 'CRIT', driver: 'EC2', watch: 50, warn: 80, crit: 100 },
  { tag: 'robotics_club', owner: 'arjun.mehta@lab.edu', budget: 350, spend: 294, forecast: 490, tier: 'CRIT', driver: 'EC2', watch: 50, warn: 80, crit: 100 },
  { tag: 'nlp_team', owner: 'sara.lin@lab.edu', budget: 600, spend: 318, forecast: 530, tier: 'WATCH', driver: 'RDS', watch: 50, warn: 80, crit: 100 },
  { tag: 'vision_group', owner: 'dev.patel@lab.edu', budget: 250, spend: 112, forecast: 187, tier: 'CALM', driver: 'S3', watch: 50, warn: 80, crit: 100 },
];

const INITIAL_UNTAGGED = [
  { id: 'unassigned_ec2', resource: 'Untagged EC2 compute', cost: 24.0, assigned: false },
  { id: 'unassigned_nat', resource: 'Untagged NAT Gateway', cost: 15.0, assigned: false },
  { id: 'unassigned_s3', resource: 'Untagged S3 storage', cost: 9.0, assigned: false },
];

const TIER_BADGES = {
  CRIT: 'bg-critBg border-critBorder text-critText',
  WARN: 'bg-warnBg border-warnBorder text-warnText',
  WATCH: 'bg-watchBg border-watchBorder text-watchText',
  CALM: 'bg-calmBg border-calmBorder text-calmText',
};

function mapApiTier(effectiveTier) {
  if (effectiveTier === 'CRIT' || effectiveTier === 'FORECAST_CRIT') return 'CRIT';
  if (effectiveTier === 'WARN') return 'WARN';
  if (effectiveTier === 'WATCH') return 'WATCH';
  return 'CALM';
}

export default function AdminPage() {
  const { auth, logout } = useAuth();
  const [token, setToken] = useState(auth.token || 'finops-token');
  const [apiConnected, setApiConnected] = useState(false);
  const [asOf, setAsOf] = useState('2026-11-18');
  const [projects, setProjects] = useState(FALLBACK_PROJECTS);
  const [untagged, setUntagged] = useState(INITIAL_UNTAGGED);
  const [filterTier, setFilterTier] = useState('ALL');
  const [search, setSearch] = useState('');
  const [banner, setBanner] = useState('');

  const [editIdx, setEditIdx] = useState(-1);
  const [tag, setTag] = useState('');
  const [owner, setOwner] = useState('');
  const [budget, setBudget] = useState('');
  const [watch, setWatch] = useState(50);
  const [warn, setWarn] = useState(80);
  const [crit, setCrit] = useState(100);
  const [formError, setFormError] = useState('');

  const isFinOps = token === 'finops-token';

  const showToast = useCallback((msg) => {
    setBanner(msg);
    setTimeout(() => setBanner(''), 3500);
  }, []);

  const fetchLive = useCallback(async () => {
    try {
      const headers = { Authorization: `Bearer ${token}` };
      const [projRes, budRes] = await Promise.all([
        fetch('/api/projects', { headers }),
        fetch('/api/budgets', { headers }),
      ]);
      if (!projRes.ok || !budRes.ok) throw new Error('API unavailable');
      const projData = await projRes.json();
      const budData = await budRes.json();

      const rulesById = Object.fromEntries((budData.budgets || []).map((b) => [b.project_id, b]));
      const mapped = (projData.projects || []).map((p) => {
        const rule = rulesById[p.project_id] || {};
        const thresholds = rule.thresholds || [50, 80, 100];
        return {
          tag: p.project_id,
          owner: p.owner_email || rule.owner_email || '',
          budget: p.monthly_budget ?? rule.monthly_budget ?? 500,
          spend: Math.round(p.spend || 0),
          forecast: Math.round(p.forecast_spend ?? p.spend ?? 0),
          tier: mapApiTier(p.effective_tier),
          driver: p.top_drivers?.[0]?.service || 'N/A',
          watch: thresholds[0],
          warn: thresholds[1],
          crit: thresholds[2],
        };
      });
      setProjects(mapped);
      if (projData.as_of) setAsOf(projData.as_of);

      const uDrivers = projData.unassigned?.top_drivers || [];
      if (uDrivers.length > 0) {
        setUntagged(
          uDrivers.map((d, idx) => ({
            id: `unassigned_${idx + 1}`,
            resource: `Untagged ${d.service}`,
            cost: Number(d.amount || 0),
            assigned: false,
          }))
        );
      }
      setApiConnected(true);
    } catch {
      setApiConnected(false);
    }
  }, [token]);

  useEffect(() => {
    setToken(auth.token || 'finops-token');
  }, [auth.token]);

  useEffect(() => {
    fetchLive();
  }, [fetchLive]);

  const breachCount = projects.filter((p) => p.tier === 'CRIT' || p.tier === 'WARN').length;
  const totalBudgetCap = projects.reduce((acc, p) => acc + Number(p.budget || 0), 0);
  const untaggedTotal = untagged.filter((u) => !u.assigned).reduce((acc, u) => acc + u.cost, 0);

  const filtered = projects.filter((p) => {
    const matchTier = filterTier === 'ALL' || p.tier === filterTier;
    const q = search.trim().toLowerCase();
    const matchSearch = !q || p.tag.toLowerCase().includes(q) || p.owner.toLowerCase().includes(q);
    return matchTier && matchSearch;
  });

  function resetForm() {
    setEditIdx(-1);
    setTag('');
    setOwner('');
    setBudget('');
    setWatch(50);
    setWarn(80);
    setCrit(100);
    setFormError('');
  }

  function handleEdit(idx) {
    const p = projects[idx];
    setEditIdx(idx);
    setTag(p.tag);
    setOwner(p.owner);
    setBudget(String(p.budget));
    setWatch(p.watch);
    setWarn(p.warn);
    setCrit(p.crit);
    setFormError('');
  }

  async function handleRunCheck() {
    if (!isFinOps) {
      showToast('Viewer role cannot run checks. Switch to FinOps token.');
      return;
    }
    try {
      const res = await fetch(`/api/run-check?as_of=${encodeURIComponent(asOf)}`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      await fetchLive();
      showToast(
        `Check complete (${asOf}): ${data.metrics.alerts_sent} sent, ${data.metrics.suppressed} suppressed.`
      );
    } catch {
      showToast('Backend API not reachable; using local preview state.');
    }
  }

  async function handleSubmit(e) {
    e.preventDefault();
    if (!isFinOps) {
      setFormError('Read-only Viewer token cannot modify budgets.');
      return;
    }
    const cleanTag = tag.trim();
    const cleanOwner = owner.trim();
    const numBudget = Number(budget);

    if (!cleanTag) {
      setFormError('Enter a project tag identifier such as lab-ml.');
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanOwner)) {
      setFormError('Enter a valid owner email address.');
      return;
    }
    if (!numBudget || numBudget < 50) {
      setFormError('Enter a monthly budget of at least $50.');
      return;
    }
    if (!(0 < watch && watch < warn && warn < crit)) {
      setFormError('Thresholds must be strictly ascending (Watch < Warn < Crit).');
      return;
    }

    setFormError('');
    if (apiConnected && editIdx >= 0) {
      try {
        const res = await fetch(`/api/budgets/${encodeURIComponent(cleanTag)}`, {
          method: 'PUT',
          headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
          body: JSON.stringify({
            monthly_budget: numBudget,
            owner_email: cleanOwner,
            thresholds: [watch, warn, crit],
          }),
        });
        const body = await res.json();
        if (!res.ok) {
          setFormError(body.error || 'Failed to update budget');
          return;
        }
        await fetchLive();
        resetForm();
        showToast('Budget rule saved via API.');
        return;
      } catch {
        // Fall through to local state update
      }
    }

    if (editIdx >= 0) {
      setProjects((prev) =>
        prev.map((p, i) => {
          if (i !== editIdx) return p;
          const fcPct = Math.round((p.forecast / numBudget) * 100);
          const usedPct = Math.round((p.spend / numBudget) * 100);
          const tier =
            fcPct >= crit || usedPct >= crit ? 'CRIT' : usedPct >= warn ? 'WARN' : usedPct >= watch ? 'WATCH' : 'CALM';
          return { ...p, tag: cleanTag, owner: cleanOwner, budget: numBudget, watch, warn, crit, tier };
        })
      );
    } else {
      setProjects((prev) => [
        ...prev,
        {
          tag: cleanTag,
          owner: cleanOwner,
          budget: numBudget,
          spend: Math.round(numBudget * 0.34),
          forecast: Math.round(numBudget * 0.56),
          tier: 'CALM',
          driver: 'EC2',
          watch,
          warn,
          crit,
        },
      ]);
    }
    resetForm();
    showToast('Budget rule saved.');
  }

  function handleAssign(idx) {
    setUntagged((prev) => prev.map((item, i) => (i === idx ? { ...item, assigned: true } : item)));
    showToast(`Resource ${untagged[idx].id} assigned to platform_ops for FinOps tracking.`);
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
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center gap-2 px-3 py-2 rounded-xl bg-card border border-line caption-4 font-mono text-navyDeep">
            <span className={`w-2 h-2 rounded-full ${apiConnected ? 'bg-calmText' : 'bg-warnText'}`} />
            <span>{auth.signedIn ? auth.email : apiConnected ? 'API Connected' : 'Local Preview'}</span>
          </div>
          <Link to="/login" className="btn-secondary button-sm">
            {auth.signedIn ? 'Switch user' : 'Sign in'}
          </Link>
          {auth.signedIn && (
            <button type="button" onClick={logout} className="btn-secondary button-sm">
              Sign out
            </button>
          )}
          <select
            aria-label="Cognito role token"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            className="rounded-xl bg-card border border-line px-3 py-2 caption-4 font-mono text-navyDeep"
          >
            <option value="finops-token">FinOps (read &amp; write)</option>
            <option value="viewer-token">Viewer (read only)</option>
          </select>
          <input
            type="date"
            aria-label="Evaluation date"
            value={asOf}
            onChange={(e) => setAsOf(e.target.value)}
            className="rounded-xl bg-card border border-line px-3 py-2 caption-4 font-mono text-navyDeep"
          />
          <button
            type="button"
            disabled={!isFinOps}
            onClick={handleRunCheck}
            className="btn-primary button-sm disabled:opacity-45"
          >
            Run check
          </button>
        </div>
      </header>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 font-mono">
        <div {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-5 space-y-1">
          <div className="caption-4 text-inkMuted">Tracked Projects</div>
          <div className="heading-4 text-navyDeep">{projects.length}</div>
          <div className="caption-5 text-inkSecondary">Tracked via user:Project</div>
        </div>
        <div {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-5 space-y-1">
          <div className="caption-4 text-inkMuted">Active Breaches</div>
          <div className="heading-4 text-critText">{breachCount}</div>
          <div className="caption-5 text-critText">CRIT or WARN active</div>
        </div>
        <div {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-5 space-y-1">
          <div className="caption-4 text-inkMuted">Monthly Budget Cap</div>
          <div className="heading-4 text-navyBright">${totalBudgetCap.toLocaleString()}</div>
          <div className="caption-5 text-inkSecondary">Across configured rules</div>
        </div>
        <div {...cardMotionProps} className="cloud-hover-card bg-card border border-line rounded-2xl p-5 space-y-1">
          <div className="caption-4 text-inkMuted">Untagged Spend</div>
          <div className="heading-4 text-warnText">${untaggedTotal.toFixed(2)}</div>
          <div className="caption-5 text-inkSecondary">Pending FinOps triage</div>
        </div>
      </div>

      {banner && (
        <div role="status" aria-live="polite" className="rounded-xl bg-calmBg border border-calmBorder px-4 py-3 caption-1 text-calmText">
          {banner}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <section {...cardMotionProps} className="cloud-hover-card lg:col-span-8 bg-card border border-line rounded-2xl p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label="Filter projects by tier">
              {['ALL', 'CRIT', 'WARN', 'WATCH', 'CALM'].map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => setFilterTier(t)}
                  className={`px-3 py-1.5 rounded-lg caption-4 font-mono ${
                    filterTier === t ? 'bg-navyMid text-white' : 'bg-inset text-inkSecondary hover:text-inkPrimary'
                  }`}
                >
                  {t === 'ALL' ? 'All' : t.charAt(0) + t.slice(1).toLowerCase()}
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

          <div className="overflow-x-auto">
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
                {filtered.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-6 text-center text-inkMuted">No project rules match the current filter.</td>
                  </tr>
                ) : (
                  filtered.map((p) => {
                    const idx = projects.indexOf(p);
                    return (
                      <tr key={p.tag} className="border-b border-line last:border-b-0">
                        <td className="py-3 pr-3">
                          <div className="text-navyDeep font-semibold">{p.tag}</div>
                          <div className="caption-5 text-inkMuted font-sans">{p.owner}</div>
                        </td>
                        <td className="py-3 pr-3 text-navyDeep">${p.budget}</td>
                        <td className="py-3 pr-3 text-inkSecondary">${p.spend} / ${p.forecast}</td>
                        <td className="py-3 pr-3">
                          <span className={`px-2 py-0.5 rounded border caption-5 ${TIER_BADGES[p.tier]}`}>{p.tier}</span>
                        </td>
                        <td className="py-3 pr-3 text-navyBright">{p.driver}</td>
                        <td className="py-3 text-right">
                          <button type="button" onClick={() => handleEdit(idx)} className="btn-secondary button-xsm px-2 py-1">Edit</button>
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
            <h2 className="title-2 text-inkPrimary">{editIdx >= 0 ? `Edit ${projects[editIdx].tag}` : 'Add project budget'}</h2>
            {editIdx >= 0 && (
              <button type="button" onClick={resetForm} className="caption-4 text-cobalt hover:underline">New rule</button>
            )}
          </div>

          <form onSubmit={handleSubmit} noValidate className="space-y-3">
            <div>
              <label htmlFor="admin-tag" className="block caption-3 text-inkPrimary mb-1">Project tag (user:Project)</label>
              <input id="admin-tag" type="text" value={tag} onChange={(e) => setTag(e.target.value)} placeholder="lab-ml" className="w-full rounded-lg bg-subtle border border-lineStrong px-3 py-2 body-6 font-mono text-inkPrimary placeholder:text-inkMuted" />
            </div>
            <div>
              <label htmlFor="admin-owner" className="block caption-3 text-inkPrimary mb-1">Owner email</label>
              <input id="admin-owner" type="email" value={owner} onChange={(e) => setOwner(e.target.value)} placeholder="owner@campuslab.edu" className="w-full rounded-lg bg-subtle border border-lineStrong px-3 py-2 body-6 text-inkPrimary placeholder:text-inkMuted" />
            </div>
            <div>
              <label htmlFor="admin-budget" className="block caption-3 text-inkPrimary mb-1">Monthly budget (USD)</label>
              <input id="admin-budget" type="number" min="50" max="50000" value={budget} onChange={(e) => setBudget(e.target.value)} placeholder="450" className="w-full rounded-lg bg-subtle border border-lineStrong px-3 py-2 body-6 font-mono text-inkPrimary placeholder:text-inkMuted" />
            </div>
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label htmlFor="admin-watch" className="block caption-5 text-inkMuted mb-1">Watch %</label>
                <input id="admin-watch" type="number" value={watch} onChange={(e) => setWatch(Number(e.target.value))} min="10" max="90" className="w-full rounded-lg bg-subtle border border-lineStrong px-2 py-1.5 caption-2 font-mono text-inkPrimary" />
              </div>
              <div>
                <label htmlFor="admin-warn" className="block caption-5 text-inkMuted mb-1">Warn %</label>
                <input id="admin-warn" type="number" value={warn} onChange={(e) => setWarn(Number(e.target.value))} min="20" max="99" className="w-full rounded-lg bg-subtle border border-lineStrong px-2 py-1.5 caption-2 font-mono text-inkPrimary" />
              </div>
              <div>
                <label htmlFor="admin-crit" className="block caption-5 text-inkMuted mb-1">Crit %</label>
                <input id="admin-crit" type="number" value={crit} onChange={(e) => setCrit(Number(e.target.value))} min="50" max="200" className="w-full rounded-lg bg-subtle border border-lineStrong px-2 py-1.5 caption-2 font-mono text-inkPrimary" />
              </div>
            </div>
            <p role="status" aria-live="polite" className="caption-4 text-critText min-h-[16px]">{formError}</p>
            <button type="submit" disabled={!isFinOps} className="w-full btn-primary button-sm disabled:opacity-45">
              Save rule to DynamoDB
            </button>
          </form>
        </section>
      </div>

      <section {...cardMotionProps} className="cloud-hover-card bg-card border border-lineStrong rounded-2xl p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="title-2 text-inkPrimary">Untagged spend triage bucket</h2>
            <p className="body-6 text-inkSecondary">Resources missing the user:Project tag route to unassigned for weekly FinOps review.</p>
          </div>
          <span className="px-3 py-1 rounded-lg bg-warnBg border border-warnBorder caption-3 font-mono text-warnText">
            ${untaggedTotal.toFixed(2)} unassigned
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {untagged.map((item, idx) => (
            <div key={item.id} className="rounded-xl bg-inset border border-line p-4 flex flex-wrap items-center justify-between gap-3">
              <div className="space-y-0.5">
                <div className="title-4 text-inkPrimary">{item.resource}</div>
                <div className="caption-4 font-mono text-inkMuted">{item.id} · ${item.cost.toFixed(2)}</div>
              </div>
              {item.assigned ? (
                <span className="px-2.5 py-1 rounded-lg bg-calmBg border border-calmBorder caption-4 font-mono text-calmText">
                  Assigned to platform_ops
                </span>
              ) : (
                <button type="button" onClick={() => handleAssign(idx)} className="btn-secondary button-xsm">
                  Assign tag owner
                </button>
              )}
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

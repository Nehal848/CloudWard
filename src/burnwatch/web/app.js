const tierColor = {
  OK: 'var(--ok)', WATCH: 'var(--watch)', WARN: 'var(--warn)',
  FORECAST_CRIT: 'var(--fcrit)', CRIT: 'var(--crit)'
};
const tokenEl = document.getElementById('tokenSelect');
const jwtInput = document.getElementById('jwtInput');
const localAuthWrap = document.getElementById('localAuthWrap');
const cognitoAuthWrap = document.getElementById('cognitoAuthWrap');
const runBtn = document.getElementById('runBtn');
const editorEl = document.getElementById('budgetEditor');
const statusEl = document.getElementById('statusMsg');
const editProjectEl = document.getElementById('editProject');
const editBudgetEl = document.getElementById('editBudget');
const editEmailEl = document.getElementById('editEmail');

let runtimeConfig = { mode: 'local', apiBaseUrl: '' };
let latestBudgets = [];

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function apiUrl(path) {
  const base = (runtimeConfig.apiBaseUrl || '').replace(/\/+$/, '');
  return base + path;
}

function activeToken() {
  if (runtimeConfig.mode === 'aws') {
    return (jwtInput?.value || sessionStorage.getItem('burnwatch_jwt') || '').trim();
  }
  return tokenEl.value;
}

function headers() {
  return { 'Authorization': 'Bearer ' + activeToken(), 'Content-Type': 'application/json' };
}

function parseJwtGroups(token) {
  try {
    const parts = token.split('.');
    if (parts.length !== 3) return [];
    const payload = JSON.parse(atob(parts[1].replace(/-/g, '+').replace(/_/g, '/')));
    const groups = payload['cognito:groups'];
    return Array.isArray(groups) ? groups : [];
  } catch {
    return [];
  }
}

function isFinOps() {
  if (runtimeConfig.mode === 'aws') {
    return parseJwtGroups(activeToken()).includes('FinOps');
  }
  return tokenEl.value === 'finops-token';
}

async function readErrorMessage(res, fallback) {
  try {
    const body = await res.json();
    if (body && body.error) return `${body.error} (${res.status})`;
  } catch {
    // Ignore non-JSON error bodies
  }
  return `${fallback} (${res.status})`;
}

async function initConfig() {
  try {
    const res = await fetch('/config.json');
    if (res.ok) {
      const cfg = await res.json();
      if (cfg && cfg.apiBaseUrl) {
        runtimeConfig = { mode: cfg.mode || 'aws', apiBaseUrl: cfg.apiBaseUrl };
      }
    }
  } catch {
    // Local offline mode uses relative /api routes
  }
  const awsMode = runtimeConfig.mode === 'aws';
  localAuthWrap.classList.toggle('hidden', awsMode);
  cognitoAuthWrap.classList.toggle('hidden', !awsMode);
  if (awsMode && sessionStorage.getItem('burnwatch_jwt')) {
    jwtInput.value = sessionStorage.getItem('burnwatch_jwt');
  }
}

async function loadAll() {
  editorEl.classList.toggle('hidden', !isFinOps());
  runBtn.disabled = !isFinOps();
  if (runtimeConfig.mode === 'aws' && !activeToken()) {
    statusEl.textContent = 'Enter Cognito JWT to load data';
    return;
  }
  try {
    const [projRes, alertRes, budRes] = await Promise.all([
      fetch(apiUrl('/api/projects'), { headers: headers() }),
      fetch(apiUrl('/api/alerts'), { headers: headers() }),
      fetch(apiUrl('/api/budgets'), { headers: headers() })
    ]);
    const errors = [];
    if (projRes.ok) renderProjects(await projRes.json());
    else errors.push(await readErrorMessage(projRes, 'Failed to load projects'));

    if (alertRes.ok) renderAlerts(await alertRes.json());
    else errors.push(await readErrorMessage(alertRes, 'Failed to load alerts'));

    if (budRes.ok) renderBudgetEditor(await budRes.json());
    else errors.push(await readErrorMessage(budRes, 'Failed to load budgets'));

    if (errors.length) {
      statusEl.textContent = errors[0];
    }
  } catch (err) {
    statusEl.textContent = `Backend unreachable: ${err?.message || 'network error'}`;
  }
}

function renderProjects(data) {
  document.getElementById('runMeta').textContent =
    `As of ${data.as_of} | Period ${data.billing_period} | Run ${data.run_id}`;
  document.getElementById('asOfInput').value = data.as_of;

  const fr = data.freshness;
  const frBadge = document.getElementById('freshnessBadge');
  const frPanel = document.getElementById('freshnessPanel');
  if (fr) {
    const safeStatus = String(fr.status || 'UNKNOWN').replace(/[^A-Za-z0-9_-]/g, '');
    frBadge.textContent = safeStatus;
    frBadge.className = `badge fresh-${safeStatus}`;
    const ingestedTxt = fr.ingested_at ? escapeHtml(fr.ingested_at.slice(0, 19).replace('T', ' ')) : 'N/A';
    frPanel.innerHTML =
      `Latest usage: <strong>${escapeHtml(fr.latest_usage_date || 'N/A')}</strong> (${Number(fr.active_usage_days || 0)} active day(s))<br>` +
      `Ingested: ${ingestedTxt} UTC<br>` +
      `${escapeHtml(fr.note)}`;
  }

  const alloc = data.allocation;
  const allocPanel = document.getElementById('allocationPanel');
  if (alloc) {
    const covTxt = alloc.tag_coverage_pct !== null && alloc.tag_coverage_pct !== undefined
      ? `${Number(alloc.tag_coverage_pct).toFixed(1)}%`
      : 'N/A (no positive spend)';
    const gaps = (alloc.service_attribution || [])
      .filter(s => s.unassigned_spend > 0)
      .slice(0, 3)
      .map(s => {
        const scov = s.tag_coverage_pct !== null && s.tag_coverage_pct !== undefined
          ? `${Number(s.tag_coverage_pct).toFixed(0)}% cov` : 'N/A';
        return `${escapeHtml(s.service)}: $${Number(s.unassigned_spend).toFixed(2)} untagged (${scov})`;
      })
      .join('<br>') || 'No untagged services';
    const creditsTxt = alloc.credits_total ? ` &bull; Credits: $${Number(alloc.credits_total).toFixed(2)}` : '';
    allocPanel.innerHTML =
      `Tag coverage (positive spend): <strong>${escapeHtml(covTxt)}</strong><br>` +
      `Net: $${Number(alloc.total_spend).toFixed(2)} &bull; Tagged+: $${Number(alloc.tagged_positive_spend).toFixed(2)} &bull; Unassigned+: $${Number(alloc.unassigned_positive_spend).toFixed(2)}${creditsTxt}<br>` +
      `${gaps}`;
  }

  const hist = data.historical;
  const histPanel = document.getElementById('historicalPanel');
  if (hist) {
    const pctTxt = hist.mom_change_pct !== null && hist.mom_change_pct !== undefined
      ? `${hist.mom_change_pct >= 0 ? '+' : ''}${Number(hist.mom_change_pct).toFixed(1)}%`
      : 'N/A';
    const topInc = (hist.major_increases?.services || [])
      .slice(0, 2)
      .map(s => `${escapeHtml(s.service)}: +$${Number(s.delta_amount).toFixed(2)}`)
      .join(', ') || 'None';
    histPanel.innerHTML =
      `Current MTD: <strong>$${Number(hist.current_spend).toFixed(2)}</strong> vs Prior Comparable MTD: $${Number(hist.previous_spend).toFixed(2)} (<strong>${escapeHtml(pctTxt)}</strong>)<br>` +
      `Top service increases: ${topInc}<br>` +
      `${escapeHtml(hist.comparison_note)}`;
  }

  const grid = document.getElementById('projectsGrid');
  grid.innerHTML = '';
  for (const p of data.projects || []) {
    const pct = p.pct_used !== null && p.pct_used !== undefined ? Math.min(Math.max(Number(p.pct_used), 0), 100) : 100;
    const pctLabel = p.pct_used !== null && p.pct_used !== undefined ? `${Number(p.pct_used).toFixed(1)}%` : 'N/A (zero budget)';
    const fc = p.forecast_pct !== null && p.forecast_pct !== undefined
      ? `${Number(p.forecast_pct).toFixed(0)}% ($${Number(p.forecast_spend).toFixed(0)})` : 'N/A';
    const fd = p.forecast_details;
    const fcMeta = fd
      ? `Forecast (${escapeHtml(fd.methodology)}, data maturity: ${escapeHtml(fd.data_quality)} - not accuracy): ${Number(fd.days_elapsed)}d elapsed / ${Number(fd.days_remaining)}d left`
      : '';
    const momTxt = p.mom_comparison && p.mom_comparison.mom_change_pct !== null && p.mom_comparison.mom_change_pct !== undefined
      ? ` &bull; MTD delta: ${p.mom_comparison.mom_change_pct >= 0 ? '+' : ''}${Number(p.mom_comparison.mom_change_pct).toFixed(1)}%`
      : '';
    const drivers = (p.top_drivers || [])
      .map(d => `<li>${escapeHtml(d.service)}: $${Number(d.amount).toFixed(2)} (${Number(d.share_pct).toFixed(0)}%)</li>`).join('');
    const safeTier = String(p.effective_tier || 'OK').replace(/[^A-Za-z0-9_-]/g, '');
    const card = document.createElement('div');
    card.className = 'card';
    card.innerHTML = `
      <div class="card-head"><strong>${escapeHtml(p.project_id)}</strong><span class="badge tier-${safeTier}">${escapeHtml(p.display_tier)}</span></div>
      <div class="meta">$${Number(p.spend).toFixed(2)} / $${Number(p.monthly_budget).toFixed(0)} (${escapeHtml(pctLabel)}) &bull; Forecast: ${escapeHtml(fc)}${momTxt}</div>
      <div class="bar-wrap"><div class="bar-fill" style="width:${pct}%;background:${tierColor[p.effective_tier] || 'var(--ok)'}"></div>
      <div class="bar-marker" style="left:${pct}%"></div></div>
      <div class="meta">Owner: ${escapeHtml(p.owner_name)} (${escapeHtml(p.owner_email)})<br>Last alert: ${escapeHtml(p.last_alert_at || 'Never')}${fcMeta ? '<br>' + fcMeta : ''}</div>
      <ul class="drivers">${drivers}</ul>`;
    grid.appendChild(card);
  }
  const u = data.unassigned || { spend: 0, top_drivers: [] };
  const uDrivers = (u.top_drivers || []).map(d => `${escapeHtml(d.service)}: $${Number(d.amount).toFixed(2)}`).join(', ') || 'None';
  const missingList = (alloc?.missing_attribution || [])
    .map(m => `${escapeHtml(m.project_id)} (${escapeHtml(m.reason)}: $${Number(m.spend).toFixed(2)})`)
    .join(', ');
  document.getElementById('unassignedPanel').innerHTML =
    `<strong>$${Number(u.spend || 0).toFixed(2)}</strong> untagged/unbudgeted spend.<br>Drivers: ${uDrivers}` +
    (missingList ? `<br>Missing attribution: ${missingList}` : '');

  const acctCard = document.getElementById('accountsPanelCard');
  const acctPanel = document.getElementById('accountsPanel');
  const ab = data.account_breakdown;
  if (ab && ab.available && (ab.accounts || []).length) {
    acctCard.classList.remove('hidden');
    acctPanel.innerHTML = ab.accounts.map(a => {
      const aCov = a.tag_coverage_pct !== null && a.tag_coverage_pct !== undefined
        ? `${Number(a.tag_coverage_pct).toFixed(1)}% tagged` : 'N/A (no positive spend)';
      const projLines = (a.projects || [])
        .map(pr => `<li>${escapeHtml(pr.project_id)}: $${Number(pr.spend).toFixed(2)}</li>`)
        .join('');
      return `<div class="card">
        <div class="card-head"><strong>Account ${escapeHtml(a.account_id)}</strong><span class="meta">${escapeHtml(aCov)}</span></div>
        <div class="meta">Total: $${Number(a.total_spend).toFixed(2)} &bull; Unassigned: $${Number(a.unassigned_spend).toFixed(2)}</div>
        <ul class="drivers">${projLines}</ul>
      </div>`;
    }).join('');
  } else {
    acctCard.classList.add('hidden');
    acctPanel.innerHTML = '';
  }

  renderAnomalies(data.anomalies);
  renderForecastComparison(data.forecast_comparison);
  renderRecommendations(data.recommendations || []);
}

function renderAnomalies(anomData) {
  const el = document.getElementById('anomaliesPanel');
  const items = anomData?.anomalies || [];
  if (!items.length) {
    el.textContent = anomData?.summary || 'No cost anomalies detected.';
    return;
  }
  el.innerHTML = `<div class="meta">${escapeHtml(anomData.summary)}</div>` + items.map(a => {
    const safeSev = String(a.severity || 'LOW').replace(/[^A-Za-z0-9_-]/g, '');
    return `
    <div class="alert-item">
      <div class="card-head"><strong>${escapeHtml(a.where)}</strong><span class="badge sev-${safeSev}">${escapeHtml(a.severity)}</span></div>
      <div>${escapeHtml(a.what_changed)}</div>
      <div class="meta">Why: ${escapeHtml(a.why_flagged)}<br>Next: ${escapeHtml(a.suggested_investigation)}</div>
    </div>`;
  }).join('');
}

function renderForecastComparison(fc) {
  const el = document.getElementById('forecastComparisonPanel');
  if (!fc || !fc.models || !Object.keys(fc.models).length) {
    el.textContent = fc?.selection_reason || 'No forecast comparison data available.';
    return;
  }
  const rows = Object.entries(fc.models).map(([name, m]) => {
    const mae = m.mae !== null && m.mae !== undefined ? `$${Number(m.mae).toFixed(2)}` : 'N/A';
    const rmse = m.rmse !== null && m.rmse !== undefined ? `$${Number(m.rmse).toFixed(2)}` : 'N/A';
    const mape = m.mape_pct !== null && m.mape_pct !== undefined ? `${Number(m.mape_pct).toFixed(1)}%` : 'N/A';
    const pred = m.current_period_forecast !== null && m.current_period_forecast !== undefined
      ? `$${Number(m.current_period_forecast).toFixed(2)}` : 'N/A';
    const active = name === fc.deployed_model ? ' <strong>(deployed)</strong>' : '';
    return `<tr><td>${escapeHtml(name)}${active}</td><td>${Number(m.points || 0)}</td><td>${mae}</td><td>${rmse}</td><td>${mape}</td><td>${pred}</td></tr>`;
  }).join('');
  el.innerHTML =
    `<div class="meta">${escapeHtml(fc.selection_reason)}</div>` +
    `<table class="table-wrap"><thead><tr><th>Model</th><th>Pts</th><th>MAE</th><th>RMSE</th><th>MAPE</th><th>Current Pred</th></tr></thead>` +
    `<tbody>${rows}</tbody></table>`;
}

async function updateRecommendationStatus(recId, status) {
  statusEl.textContent = 'Updating recommendation...';
  try {
    const res = await fetch(apiUrl('/api/recommendations/' + encodeURIComponent(recId)), {
      method: 'PUT',
      headers: headers(),
      body: JSON.stringify({ status })
    });
    statusEl.textContent = res.ok
      ? `Recommendation ${status}`
      : await readErrorMessage(res, 'Recommendation update failed');
    await loadAll();
  } catch (err) {
    statusEl.textContent = `Recommendation update failed: ${err?.message || 'network error'}`;
  }
}

function renderRecommendations(recs) {
  const el = document.getElementById('recommendationsPanel');
  if (!recs.length) {
    el.textContent = 'No optimization recommendations generated.';
    return;
  }
  const canEdit = isFinOps();
  el.innerHTML = recs.map(r => {
    const impactAmt = r.potential_impact?.amount !== null && r.potential_impact?.amount !== undefined
      ? `$${Number(r.potential_impact.amount).toFixed(2)}` : 'N/A';
    const safeRecStatus = String(r.status || 'OPEN').replace(/[^A-Za-z0-9_-]/g, '');
    const recIdAttr = escapeHtml(r.recommendation_id);
    const actions = canEdit
      ? `<div class="controls" style="margin-top:6px;">` +
        `<button class="btn-sm" type="button" data-rec-id="${recIdAttr}" data-rec-status="ACKNOWLEDGED">Acknowledge</button>` +
        `<button class="btn-sm" type="button" data-rec-id="${recIdAttr}" data-rec-status="DISMISSED">Dismiss</button>` +
        `<button class="btn-sm" type="button" data-rec-id="${recIdAttr}" data-rec-status="OPEN">Reopen</button></div>`
      : '';
    return `<div class="alert-item">
      <div class="card-head"><strong>${escapeHtml(r.category)} (${escapeHtml(r.service || r.project_id || 'All')})</strong><span class="badge rec-${safeRecStatus}">${escapeHtml(r.status)}</span></div>
      <div>${escapeHtml(r.what_changed)}</div>
      <div class="meta">Where: ${escapeHtml(r.where)} | Confidence: ${escapeHtml(r.confidence)} | Impact (${escapeHtml(r.potential_impact?.type)}): ${impactAmt}<br>` +
      `Why: ${escapeHtml(r.why_flagged)}<br>Action: ${escapeHtml(r.suggested_next_action)}</div>
      ${actions}
    </div>`;
  }).join('');
}

document.getElementById('recommendationsPanel').addEventListener('click', (event) => {
  const btn = event.target.closest('button[data-rec-id][data-rec-status]');
  if (!btn) return;
  updateRecommendationStatus(btn.dataset.recId, btn.dataset.recStatus);
});

function renderAlerts(data) {
  const feed = document.getElementById('alertsFeed');
  const items = data.alerts || [];
  if (!items.length) { feed.textContent = 'No alerts emitted yet.'; return; }
  feed.innerHTML = items.slice().reverse().map(a => {
    const aPct = a.pct_used !== null && a.pct_used !== undefined ? `${Number(a.pct_used).toFixed(0)}%` : 'N/A';
    const topSvc = (a.top_drivers && a.top_drivers[0]?.service) || 'N/A';
    return `<div class="alert-item"><strong>${escapeHtml(a.project_id)}</strong> [${escapeHtml(a.display_tier || a.tier)}] $${Number(a.spend).toFixed(2)} (${escapeHtml(aPct)}) &mdash; Top: ${escapeHtml(topSvc)} <span class="meta">(${escapeHtml(a.as_of)})</span></div>`;
  }).join('');
}

function syncBudgetEditorFields() {
  const selected = latestBudgets.find(b => b.project_id === editProjectEl.value) || latestBudgets[0];
  if (selected) {
    editProjectEl.value = selected.project_id;
    editBudgetEl.value = selected.monthly_budget;
    editEmailEl.value = selected.owner_email;
  } else {
    editBudgetEl.value = '';
    editEmailEl.value = '';
  }
}

function renderBudgetEditor(data) {
  const previousSelection = editProjectEl.value;
  latestBudgets = data.budgets || [];
  editProjectEl.innerHTML = latestBudgets.map(
    b => `<option value="${escapeHtml(b.project_id)}">${escapeHtml(b.project_id)} ($${Number(b.monthly_budget)})</option>`
  ).join('');
  if (previousSelection && latestBudgets.some(b => b.project_id === previousSelection)) {
    editProjectEl.value = previousSelection;
  }
  syncBudgetEditorFields();
}

editProjectEl.addEventListener('change', syncBudgetEditorFields);

tokenEl.addEventListener('change', loadAll);
document.getElementById('saveJwtBtn').addEventListener('click', () => {
  sessionStorage.setItem('burnwatch_jwt', jwtInput.value.trim());
  loadAll();
});
runBtn.addEventListener('click', async () => {
  statusEl.textContent = 'Running...';
  try {
    const res = await fetch(apiUrl('/api/run-check?as_of=' + encodeURIComponent(document.getElementById('asOfInput').value)), {
      method: 'POST', headers: headers()
    });
    statusEl.textContent = res.ok ? 'Check complete' : await readErrorMessage(res, 'Check failed');
    await loadAll();
  } catch (err) {
    statusEl.textContent = `Check failed: ${err?.message || 'network error'}`;
  }
});
document.getElementById('saveBudgetBtn').addEventListener('click', async () => {
  const proj = editProjectEl.value;
  if (!proj) {
    statusEl.textContent = 'Select a project first';
    return;
  }
  try {
    const res = await fetch(apiUrl('/api/budgets/' + encodeURIComponent(proj)), {
      method: 'PUT', headers: headers(),
      body: JSON.stringify({
        monthly_budget: Number(editBudgetEl.value),
        owner_email: editEmailEl.value
      })
    });
    statusEl.textContent = res.ok ? 'Budget updated' : await readErrorMessage(res, 'Update failed');
    await loadAll();
  } catch (err) {
    statusEl.textContent = `Update failed: ${err?.message || 'network error'}`;
  }
});

initConfig().then(loadAll);

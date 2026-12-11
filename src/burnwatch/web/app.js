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

let runtimeConfig = { mode: 'local', apiBaseUrl: '' };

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
  const [projRes, alertRes, budRes] = await Promise.all([
    fetch(apiUrl('/api/projects'), { headers: headers() }),
    fetch(apiUrl('/api/alerts'), { headers: headers() }),
    fetch(apiUrl('/api/budgets'), { headers: headers() })
  ]);
  if (projRes.ok) renderProjects(await projRes.json());
  if (alertRes.ok) renderAlerts(await alertRes.json());
  if (budRes.ok) renderBudgetEditor(await budRes.json());
}

function renderProjects(data) {
  document.getElementById('runMeta').textContent =
    `As of ${data.as_of} | Period ${data.billing_period} | Run ${data.run_id}`;
  document.getElementById('asOfInput').value = data.as_of;

  const fr = data.freshness;
  const frBadge = document.getElementById('freshnessBadge');
  const frPanel = document.getElementById('freshnessPanel');
  if (fr) {
    frBadge.textContent = fr.status;
    frBadge.className = `badge fresh-${fr.status}`;
    frPanel.innerHTML =
      `Latest usage: <strong>${fr.latest_usage_date || 'N/A'}</strong> (${fr.active_usage_days} active day(s))<br>` +
      `Ingested: ${fr.ingested_at ? fr.ingested_at.slice(0, 19).replace('T', ' ') : 'N/A'} UTC<br>` +
      `${fr.note}`;
  }

  const alloc = data.allocation;
  const allocPanel = document.getElementById('allocationPanel');
  if (alloc) {
    const covTxt = alloc.tag_coverage_pct !== null && alloc.tag_coverage_pct !== undefined
      ? `${alloc.tag_coverage_pct.toFixed(1)}%`
      : 'N/A (no positive spend)';
    const gaps = (alloc.service_attribution || [])
      .filter(s => s.unassigned_spend > 0)
      .slice(0, 3)
      .map(s => {
        const scov = s.tag_coverage_pct !== null && s.tag_coverage_pct !== undefined ? `${s.tag_coverage_pct.toFixed(0)}% cov` : 'N/A';
        return `${s.service}: $${s.unassigned_spend.toFixed(2)} untagged (${scov})`;
      })
      .join('<br>') || 'No untagged services';
    const creditsTxt = alloc.credits_total ? ` &bull; Credits: $${alloc.credits_total.toFixed(2)}` : '';
    allocPanel.innerHTML =
      `Tag coverage (positive spend): <strong>${covTxt}</strong><br>` +
      `Net: $${alloc.total_spend.toFixed(2)} &bull; Tagged+: $${alloc.tagged_positive_spend.toFixed(2)} &bull; Unassigned+: $${alloc.unassigned_positive_spend.toFixed(2)}${creditsTxt}<br>` +
      `${gaps}`;
  }

  const hist = data.historical;
  const histPanel = document.getElementById('historicalPanel');
  if (hist) {
    const pctTxt = hist.mom_change_pct !== null && hist.mom_change_pct !== undefined
      ? `${hist.mom_change_pct >= 0 ? '+' : ''}${hist.mom_change_pct.toFixed(1)}%`
      : 'N/A';
    const topInc = (hist.major_increases?.services || [])
      .slice(0, 2)
      .map(s => `${s.service}: +$${s.delta_amount.toFixed(2)}`)
      .join(', ') || 'None';
    histPanel.innerHTML =
      `Current MTD: <strong>$${hist.current_spend.toFixed(2)}</strong> vs Prior Comparable MTD: $${hist.previous_spend.toFixed(2)} (<strong>${pctTxt}</strong>)<br>` +
      `Top service increases: ${topInc}<br>` +
      `${hist.comparison_note}`;
  }

  const grid = document.getElementById('projectsGrid');
  grid.innerHTML = '';
  for (const p of data.projects) {
    const pct = p.pct_used !== null && p.pct_used !== undefined ? Math.min(Math.max(p.pct_used, 0), 100) : 100;
    const pctLabel = p.pct_used !== null && p.pct_used !== undefined ? `${p.pct_used.toFixed(1)}%` : 'N/A (zero budget)';
    const fc = p.forecast_pct !== null
      ? `${p.forecast_pct.toFixed(0)}% ($${p.forecast_spend.toFixed(0)})` : 'N/A';
    const fd = p.forecast_details;
    const fcMeta = fd
      ? `Forecast (${fd.methodology}, data maturity: ${fd.data_quality} - not accuracy): ${fd.days_elapsed}d elapsed / ${fd.days_remaining}d left`
      : '';
    const momTxt = p.mom_comparison && p.mom_comparison.mom_change_pct !== null && p.mom_comparison.mom_change_pct !== undefined
      ? ` &bull; MTD delta: ${p.mom_comparison.mom_change_pct >= 0 ? '+' : ''}${p.mom_comparison.mom_change_pct.toFixed(1)}%`
      : '';
    const drivers = p.top_drivers
      .map(d => `<li>${d.service}: $${d.amount.toFixed(2)} (${d.share_pct.toFixed(0)}%)</li>`).join('');
    const card = document.createElement('div');
    card.className = 'card';
    card.innerHTML = `
      <div class="card-head"><strong>${p.project_id}</strong><span class="badge tier-${p.effective_tier}">${p.display_tier}</span></div>
      <div class="meta">$${p.spend.toFixed(2)} / $${p.monthly_budget.toFixed(0)} (${pctLabel}) &bull; Forecast: ${fc}${momTxt}</div>
      <div class="bar-wrap"><div class="bar-fill" style="width:${pct}%;background:${tierColor[p.effective_tier] || 'var(--ok)'}"></div>
      <div class="bar-marker" style="left:${pct}%"></div></div>
      <div class="meta">Owner: ${p.owner_name} (${p.owner_email})<br>Last alert: ${p.last_alert_at || 'Never'}${fcMeta ? '<br>' + fcMeta : ''}</div>
      <ul class="drivers">${drivers}</ul>`;
    grid.appendChild(card);
  }
  const u = data.unassigned;
  const uDrivers = u.top_drivers.map(d => `${d.service}: $${d.amount.toFixed(2)}`).join(', ') || 'None';
  const missingList = (alloc?.missing_attribution || [])
    .map(m => `${m.project_id} (${m.reason}: $${m.spend.toFixed(2)})`)
    .join(', ');
  document.getElementById('unassignedPanel').innerHTML =
    `<strong>$${u.spend.toFixed(2)}</strong> untagged/unbudgeted spend.<br>Drivers: ${uDrivers}` +
    (missingList ? `<br>Missing attribution: ${missingList}` : '');

  const acctCard = document.getElementById('accountsPanelCard');
  const acctPanel = document.getElementById('accountsPanel');
  const ab = data.account_breakdown;
  if (ab && ab.available && (ab.accounts || []).length) {
    acctCard.classList.remove('hidden');
    acctPanel.innerHTML = ab.accounts.map(a => {
      const aCov = a.tag_coverage_pct !== null && a.tag_coverage_pct !== undefined
        ? `${a.tag_coverage_pct.toFixed(1)}% tagged` : 'N/A (no positive spend)';
      const projLines = (a.projects || [])
        .map(pr => `<li>${pr.project_id}: $${pr.spend.toFixed(2)}</li>`)
        .join('');
      return `<div class="card">
        <div class="card-head"><strong>Account ${a.account_id}</strong><span class="meta">${aCov}</span></div>
        <div class="meta">Total: $${a.total_spend.toFixed(2)} &bull; Unassigned: $${a.unassigned_spend.toFixed(2)}</div>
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
  el.innerHTML = `<div class="meta">${anomData.summary}</div>` + items.map(a => `
    <div class="alert-item">
      <div class="card-head"><strong>${a.where}</strong><span class="badge sev-${a.severity}">${a.severity}</span></div>
      <div>${a.what_changed}</div>
      <div class="meta">Why: ${a.why_flagged}<br>Next: ${a.suggested_investigation}</div>
    </div>`).join('');
}

function renderForecastComparison(fc) {
  const el = document.getElementById('forecastComparisonPanel');
  if (!fc || !fc.models || !Object.keys(fc.models).length) {
    el.textContent = fc?.selection_reason || 'No forecast comparison data available.';
    return;
  }
  const rows = Object.entries(fc.models).map(([name, m]) => {
    const mae = m.mae !== null && m.mae !== undefined ? `$${m.mae.toFixed(2)}` : 'N/A';
    const rmse = m.rmse !== null && m.rmse !== undefined ? `$${m.rmse.toFixed(2)}` : 'N/A';
    const mape = m.mape_pct !== null && m.mape_pct !== undefined ? `${m.mape_pct.toFixed(1)}%` : 'N/A';
    const pred = m.current_period_forecast !== null && m.current_period_forecast !== undefined
      ? `$${m.current_period_forecast.toFixed(2)}` : 'N/A';
    const active = name === fc.deployed_model ? ' <strong>(deployed)</strong>' : '';
    return `<tr><td>${name}${active}</td><td>${m.points}</td><td>${mae}</td><td>${rmse}</td><td>${mape}</td><td>${pred}</td></tr>`;
  }).join('');
  el.innerHTML =
    `<div class="meta">${fc.selection_reason}</div>` +
    `<table class="table-wrap"><thead><tr><th>Model</th><th>Pts</th><th>MAE</th><th>RMSE</th><th>MAPE</th><th>Current Pred</th></tr></thead>` +
    `<tbody>${rows}</tbody></table>`;
}

async function updateRecommendationStatus(recId, status) {
  statusEl.textContent = 'Updating recommendation...';
  const res = await fetch(apiUrl('/api/recommendations/' + encodeURIComponent(recId)), {
    method: 'PUT',
    headers: headers(),
    body: JSON.stringify({ status })
  });
  statusEl.textContent = res.ok ? `Recommendation ${status}` : 'Update failed (' + res.status + ')';
  await loadAll();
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
    const actions = canEdit
      ? `<div class="controls" style="margin-top:6px;">` +
        `<button class="btn-sm" onclick="updateRecommendationStatus('${r.recommendation_id}','ACKNOWLEDGED')">Acknowledge</button>` +
        `<button class="btn-sm" onclick="updateRecommendationStatus('${r.recommendation_id}','DISMISSED')">Dismiss</button>` +
        `<button class="btn-sm" onclick="updateRecommendationStatus('${r.recommendation_id}','OPEN')">Reopen</button></div>`
      : '';
    return `<div class="alert-item">
      <div class="card-head"><strong>${r.category} (${r.service || r.project_id || 'All'})</strong><span class="badge rec-${r.status}">${r.status}</span></div>
      <div>${r.what_changed}</div>
      <div class="meta">Where: ${r.where} | Confidence: ${r.confidence} | Impact (${r.potential_impact?.type}): ${impactAmt}<br>` +
      `Why: ${r.why_flagged}<br>Action: ${r.suggested_next_action}</div>
      ${actions}
    </div>`;
  }).join('');
}

function renderAlerts(data) {
  const feed = document.getElementById('alertsFeed');
  const items = data.alerts || [];
  if (!items.length) { feed.textContent = 'No alerts emitted yet.'; return; }
  feed.innerHTML = items.slice().reverse().map(a => {
    const aPct = a.pct_used !== null && a.pct_used !== undefined ? `${a.pct_used.toFixed(0)}%` : 'N/A';
    const topSvc = (a.top_drivers && a.top_drivers[0]?.service) || 'N/A';
    return `<div class="alert-item"><strong>${a.project_id}</strong> [${a.display_tier || a.tier}] $${a.spend.toFixed(2)} (${aPct}) &mdash; Top: ${topSvc} <span class="meta">(${a.as_of})</span></div>`;
  }).join('');
}

function renderBudgetEditor(data) {
  const sel = document.getElementById('editProject');
  const budgets = data.budgets || [];
  sel.innerHTML = budgets.map(b => `<option value="${b.project_id}">${b.project_id} ($${b.monthly_budget})</option>`).join('');
  if (budgets.length) {
    document.getElementById('editBudget').value = budgets[0].monthly_budget;
    document.getElementById('editEmail').value = budgets[0].owner_email;
  }
}

tokenEl.addEventListener('change', loadAll);
document.getElementById('saveJwtBtn').addEventListener('click', () => {
  sessionStorage.setItem('burnwatch_jwt', jwtInput.value.trim());
  loadAll();
});
runBtn.addEventListener('click', async () => {
  statusEl.textContent = 'Running...';
  const res = await fetch(apiUrl('/api/run-check?as_of=' + encodeURIComponent(document.getElementById('asOfInput').value)), {
    method: 'POST', headers: headers()
  });
  statusEl.textContent = res.ok ? 'Check complete' : 'Error (' + res.status + ')';
  await loadAll();
});
document.getElementById('saveBudgetBtn').addEventListener('click', async () => {
  const proj = document.getElementById('editProject').value;
  const res = await fetch(apiUrl('/api/budgets/' + encodeURIComponent(proj)), {
    method: 'PUT', headers: headers(),
    body: JSON.stringify({
      monthly_budget: Number(document.getElementById('editBudget').value),
      owner_email: document.getElementById('editEmail').value
    })
  });
  statusEl.textContent = res.ok ? 'Budget updated' : 'Update failed (' + res.status + ')';
  await loadAll();
});

initConfig().then(loadAll);

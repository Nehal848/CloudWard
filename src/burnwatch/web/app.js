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
  const grid = document.getElementById('projectsGrid');
  grid.innerHTML = '';
  for (const p of data.projects) {
    const pct = p.pct_used !== null && p.pct_used !== undefined ? Math.min(Math.max(p.pct_used, 0), 100) : 100;
    const pctLabel = p.pct_used !== null && p.pct_used !== undefined ? `${p.pct_used.toFixed(1)}%` : 'N/A (zero budget)';
    const fc = p.forecast_pct !== null
      ? `${p.forecast_pct.toFixed(0)}% ($${p.forecast_spend.toFixed(0)})` : 'N/A';
    const drivers = p.top_drivers
      .map(d => `<li>${d.service}: $${d.amount.toFixed(2)} (${d.share_pct.toFixed(0)}%)</li>`).join('');
    const card = document.createElement('div');
    card.className = 'card';
    card.innerHTML = `
      <div class="card-head"><strong>${p.project_id}</strong><span class="badge tier-${p.effective_tier}">${p.display_tier}</span></div>
      <div class="meta">$${p.spend.toFixed(2)} / $${p.monthly_budget.toFixed(0)} (${pctLabel}) &bull; Forecast: ${fc}</div>
      <div class="bar-wrap"><div class="bar-fill" style="width:${pct}%;background:${tierColor[p.effective_tier] || 'var(--ok)'}"></div>
      <div class="bar-marker" style="left:${pct}%"></div></div>
      <div class="meta">Owner: ${p.owner_name} (${p.owner_email})<br>Last alert: ${p.last_alert_at || 'Never'}</div>
      <ul class="drivers">${drivers}</ul>`;
    grid.appendChild(card);
  }
  const u = data.unassigned;
  const uDrivers = u.top_drivers.map(d => `${d.service}: $${d.amount.toFixed(2)}`).join(', ') || 'None';
  document.getElementById('unassignedPanel').innerHTML =
    `<strong>$${u.spend.toFixed(2)}</strong> untagged spend (no budget).<br>Drivers: ${uDrivers}`;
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

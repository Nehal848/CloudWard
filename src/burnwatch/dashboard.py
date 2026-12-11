"""Self-contained HTML dashboard renderer for BurnWatch (AWS: CloudFront + S3)."""

from __future__ import annotations

from pathlib import Path

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BurnWatch — Cloud Cost Monitor</title>
<style>
  :root {
    --bg: #0f172a; --card: #1e293b; --border: #334155; --text: #f1f5f9; --muted: #94a3b8;
    --ok: #22c55e; --watch: #eab308; --warn: #f97316; --fcrit: #ef4444; --crit: #dc2626;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); }
  header { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between;
           padding: 16px 24px; background: #111827; border-bottom: 1px solid var(--border); }
  h1 { margin: 0; font-size: 1.25rem; }
  .controls { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  input, select, button { padding: 6px 10px; border-radius: 6px; border: 1px solid var(--border);
                          background: var(--card); color: var(--text); font-size: 0.875rem; }
  button { cursor: pointer; background: #2563eb; border-color: #2563eb; font-weight: 600; }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
  main { max-width: 1200px; margin: 0 auto; padding: 20px; display: grid; gap: 20px; }
  .legend { display: flex; flex-wrap: wrap; gap: 14px; font-size: 0.8rem; color: var(--muted); }
  .dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 5px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 16px; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 16px; }
  .card-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
  .badge { padding: 2px 8px; border-radius: 999px; font-size: 0.75rem; font-weight: 700; color: #0f172a; }
  .tier-OK { background: var(--ok); }
  .tier-WATCH { background: var(--watch); }
  .tier-WARN { background: var(--warn); }
  .tier-FORECAST_CRIT { background: var(--fcrit); color: #fff; }
  .tier-CRIT { background: var(--crit); color: #fff; }
  .bar-wrap { position: relative; height: 12px; background: #0f172a; border-radius: 6px; overflow: visible; margin: 10px 0; }
  .bar-fill { height: 100%; border-radius: 6px; transition: width 0.3s; }
  .bar-marker { position: absolute; top: -3px; width: 2px; height: 18px; background: #fff; }
  .meta { font-size: 0.82rem; color: var(--muted); line-height: 1.5; }
  .drivers { margin: 8px 0 0; padding-left: 16px; font-size: 0.82rem; }
  .two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
  @media (max-width: 768px) { .two-col { grid-template-columns: 1fr; } }
  .alert-item { border-bottom: 1px solid var(--border); padding: 8px 0; font-size: 0.84rem; }
  .alert-item:last-child { border-bottom: none; }
  .hidden { display: none; }
  .status-msg { font-size: 0.82rem; color: #93c5fd; }
</style>
</head>
<body>
<header>
  <div>
    <h1>BurnWatch</h1>
    <div class="meta" id="runMeta">Loading status...</div>
  </div>
  <div class="controls">
    <label class="meta">Role Token:
      <select id="tokenSelect">
        <option value="viewer-token">Viewer (read-only)</option>
        <option value="finops-token">FinOps (read &amp; write)</option>
      </select>
    </label>
    <input type="date" id="asOfInput" value="2026-11-18">
    <button id="runBtn">Run check</button>
    <span class="status-msg" id="statusMsg"></span>
  </div>
</header>
<main>
  <div class="legend">
    <span><span class="dot" style="background:var(--ok)"></span>OK (&lt;50%)</span>
    <span><span class="dot" style="background:var(--watch)"></span>WATCH (50-79%)</span>
    <span><span class="dot" style="background:var(--warn)"></span>WARN (80-99%)</span>
    <span><span class="dot" style="background:var(--fcrit)"></span>CRIT (forecast &ge;100%)</span>
    <span><span class="dot" style="background:var(--crit)"></span>CRIT (&ge;100% actual)</span>
  </div>
  <section class="grid" id="projectsGrid"></section>
  <section class="two-col">
    <div class="card">
      <h3>Unassigned Spend</h3>
      <div id="unassignedPanel" class="meta">Loading...</div>
    </div>
    <div class="card">
      <h3>Alerts Feed</h3>
      <div id="alertsFeed" class="meta">No alerts yet.</div>
    </div>
  </section>
  <section class="card hidden" id="budgetEditor">
    <h3>Budget Editor (FinOps)</h3>
    <div class="controls">
      <select id="editProject"></select>
      <input type="number" id="editBudget" placeholder="Monthly budget ($)" min="1" step="10">
      <input type="email" id="editEmail" placeholder="Owner email">
      <button id="saveBudgetBtn">Save Budget</button>
    </div>
  </section>
</main>
<script>
const tierColor = { OK: 'var(--ok)', WATCH: 'var(--watch)', WARN: 'var(--warn)', FORECAST_CRIT: 'var(--fcrit)', CRIT: 'var(--crit)' };
const tokenEl = document.getElementById('tokenSelect');
const runBtn = document.getElementById('runBtn');
const editorEl = document.getElementById('budgetEditor');
const statusEl = document.getElementById('statusMsg');

function headers() { return { 'Authorization': 'Bearer ' + tokenEl.value, 'Content-Type': 'application/json' }; }
function isFinOps() { return tokenEl.value === 'finops-token'; }

async function loadAll() {
  editorEl.classList.toggle('hidden', !isFinOps());
  runBtn.disabled = !isFinOps();
  const [projRes, alertRes, budRes] = await Promise.all([
    fetch('/api/projects', { headers: headers() }),
    fetch('/api/alerts', { headers: headers() }),
    fetch('/api/budgets', { headers: headers() })
  ]);
  if (projRes.ok) renderProjects(await projRes.json());
  if (alertRes.ok) renderAlerts(await alertRes.json());
  if (budRes.ok) renderBudgetEditor(await budRes.json());
}

function renderProjects(data) {
  document.getElementById('runMeta').textContent = `As of ${data.as_of} | Period ${data.billing_period} | Run ${data.run_id}`;
  document.getElementById('asOfInput').value = data.as_of;
  const grid = document.getElementById('projectsGrid');
  grid.innerHTML = '';
  for (const p of data.projects) {
    const pct = Math.min(p.pct_used || 0, 100);
    const fc = p.forecast_pct !== null ? `${p.forecast_pct.toFixed(0)}% ($${p.forecast_spend.toFixed(0)})` : 'N/A';
    const drivers = p.top_drivers.map(d => `<li>${d.service}: $${d.amount.toFixed(2)} (${d.share_pct.toFixed(0)}%)</li>`).join('');
    const card = document.createElement('div');
    card.className = 'card';
    card.innerHTML = `
      <div class="card-head"><strong>${p.project_id}</strong><span class="badge tier-${p.effective_tier}">${p.display_tier}</span></div>
      <div class="meta">$${p.spend.toFixed(2)} / $${p.monthly_budget.toFixed(0)} (${p.pct_used.toFixed(1)}%) &bull; Forecast: ${fc}</div>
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
  feed.innerHTML = items.slice().reverse().map(a =>
    `<div class="alert-item"><strong>${a.project_id}</strong> [${a.display_tier}] $${a.spend.toFixed(2)} (${a.pct_used.toFixed(0)}%) &mdash; Top: ${a.top_drivers[0]?.service || 'N/A'} <span class="meta">(${a.as_of})</span></div>`
  ).join('');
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
runBtn.addEventListener('click', async () => {
  statusEl.textContent = 'Running...';
  const res = await fetch('/api/run-check?as_of=' + encodeURIComponent(document.getElementById('asOfInput').value), {
    method: 'POST', headers: headers()
  });
  statusEl.textContent = res.ok ? 'Check complete' : 'Error (' + res.status + ')';
  await loadAll();
});

document.getElementById('saveBudgetBtn').addEventListener('click', async () => {
  const proj = document.getElementById('editProject').value;
  const res = await fetch('/api/budgets/' + encodeURIComponent(proj), {
    method: 'PUT', headers: headers(),
    body: JSON.stringify({
      monthly_budget: Number(document.getElementById('editBudget').value),
      owner_email: document.getElementById('editEmail').value
    })
  });
  statusEl.textContent = res.ok ? 'Budget updated' : 'Update failed (' + res.status + ')';
  await loadAll();
});

loadAll();
</script>
</body>
</html>
"""


def write_static_dashboard(base_dir: Path) -> Path:
    """Write a static copy of the dashboard HTML to dashboard/index.html."""
    out_path = Path(base_dir) / "dashboard" / "index.html"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(DASHBOARD_HTML, encoding="utf-8")
    return out_path

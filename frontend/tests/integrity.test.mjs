import assert from 'node:assert/strict';
import test from 'node:test';
import {
  ApiError,
  getProjects,
  isJwtExpired,
  loadRuntimeConfig,
  parseJwtGroups,
  parseJwtPayload,
  resetRuntimeConfigCache,
  resolveCognitoRole,
} from '../src/api/client.js';
import { formatBudget, formatCurrency, formatPct } from '../src/utils/formatters.js';
import {
  countActiveBreaches,
  filterAdminProjects,
  mapAdminProjectRow,
} from '../src/utils/projectMappers.js';
import { evaluateSimulationState, MIN_FORECAST_DAYS } from '../src/utils/simulationLogic.js';
import { DEFAULT_AUTH, validateStoredSession } from '../src/utils/sessionValidation.js';

// AUD-02 & AUD-04 & AUD-08: Null/zero forecast, FORECAST_CRIT preservation, and budget precision
test('Admin mappers preserve null/zero forecasts, FORECAST_CRIT, and fractional budgets', () => {
  const earlyRow = mapAdminProjectRow(
    {
      project_id: 'lab-ml',
      spend: 120.5,
      monthly_budget: 500,
      actual_tier: 'OK',
      effective_tier: 'OK',
      display_tier: 'OK',
      forecast_spend: null,
      top_drivers: [{ service: 'EC2', amount: 120.5 }],
    },
    { project_id: 'lab-ml', monthly_budget: 500, owner_email: 'maya@example.edu', thresholds: [50, 80, 100] }
  );
  assert.equal(earlyRow.forecast, null);
  assert.equal(formatCurrency(earlyRow.forecast), 'N/A');

  const zeroForecastRow = mapAdminProjectRow({
    project_id: 'club-web',
    spend: 0,
    monthly_budget: 125.5,
    actual_tier: 'OK',
    effective_tier: 'OK',
    display_tier: 'OK',
    forecast_spend: 0,
    top_drivers: [],
  });
  assert.equal(zeroForecastRow.forecast, 0);
  assert.equal(formatCurrency(zeroForecastRow.forecast), '$0.00');
  assert.equal(formatBudget(zeroForecastRow.budget), '$125.50');

  const fcCritRow = mapAdminProjectRow({
    project_id: 'lab-ml',
    spend: 412,
    monthly_budget: 500,
    actual_tier: 'WARN',
    effective_tier: 'FORECAST_CRIT',
    display_tier: 'CRIT (forecast)',
    forecast_spend: 686.67,
  });
  const critRow = mapAdminProjectRow({
    project_id: 'student-api',
    spend: 160,
    monthly_budget: 150,
    actual_tier: 'CRIT',
    effective_tier: 'CRIT',
    display_tier: 'CRIT',
    forecast_spend: 266.67,
  });
  assert.equal(fcCritRow.effectiveTier, 'FORECAST_CRIT');
  assert.equal(fcCritRow.displayTier, 'CRIT (forecast)');
  assert.equal(critRow.effectiveTier, 'CRIT');
  assert.equal(filterAdminProjects([fcCritRow, critRow], 'FORECAST_CRIT', '').length, 1);
  assert.equal(filterAdminProjects([fcCritRow, critRow], 'CRIT', '').length, 1);
  assert.equal(countActiveBreaches([earlyRow, fcCritRow, critRow]), 2);

  // Live updated rule in /api/budgets takes precedence over stale latest_status snapshot budget
  const updatedRuleRow = mapAdminProjectRow(
    { project_id: 'club-web', spend: 68, monthly_budget: 200, effective_tier: 'OK' },
    { project_id: 'club-web', monthly_budget: 212.75, owner_email: 'new.owner@example.edu' }
  );
  assert.equal(updatedRuleRow.budget, 212.75);
  assert.equal(updatedRuleRow.owner, 'new.owner@example.edu');
});

// AUD-03: Simulator backend parity (MIN_FORECAST_DAYS=7, unrounded thresholds, compute_breach_id)
test('Simulator mirrors MIN_FORECAST_DAYS=7, unrounded thresholds, and compute_breach_id', () => {
  assert.equal(MIN_FORECAST_DAYS, 7);

  const day6 = evaluateSimulationState({ budget: 500, day: 6, ec2: 100, rds: 50, s3: 10, totalSpend: 200 });
  assert.equal(day6.forecast, null);
  assert.equal(day6.forecastPct, null);
  assert.equal(day6.tier, 'OK');
  assert.equal(day6.fpInput, 'lab-ml|2026-11');

  const day7 = evaluateSimulationState({ budget: 500, day: 7, ec2: 120, rds: 60, s3: 20, totalSpend: 248 });
  // 248 / 500 = 49.6% -> OK (not rounded up to 50% WATCH), forecast (248/7)*30 = 1062.86 >= 100% -> FORECAST_CRIT
  assert.equal(day7.actualTier, 'OK');
  assert.equal(day7.tier, 'FORECAST_CRIT');
  assert.equal(day7.displayTier, 'CRIT (forecast)');
  assert.equal(day7.fpInput, 'lab-ml|2026-11');
  assert.equal(formatPct(49.6), '49.6%');
});

// AUD-06: JWT decoding (base64url + UTF-8), groups, expiry, and runtime config isolation
test('JWT decoding, group enforcement, expiry, and /config.json rules behave securely', async () => {
  const b64u = (str) => Buffer.from(str, 'utf-8').toString('base64url');
  const utf8Name = 'Dr. José Ñúñez';
  const finopsJwt = `${b64u(JSON.stringify({ alg: 'RS256' }))}.${b64u(
    JSON.stringify({
      email: 'jose@example.edu',
      name: utf8Name,
      'cognito:groups': ['FinOps'],
      exp: Math.floor(Date.now() / 1000) + 3600,
    })
  )}.sig`;
  const payload = parseJwtPayload(finopsJwt);
  assert.equal(payload.name, utf8Name);
  assert.equal(isJwtExpired(finopsJwt), false);
  assert.equal(resolveCognitoRole(finopsJwt), 'FinOps');

  const viewerJwt = `${b64u(JSON.stringify({ alg: 'RS256' }))}.${b64u(
    JSON.stringify({ 'cognito:groups': ['Viewer'], exp: Math.floor(Date.now() / 1000) + 3600 })
  )}.sig`;
  assert.equal(resolveCognitoRole(viewerJwt), 'Viewer');

  const noGroupJwt = `${b64u(JSON.stringify({ alg: 'RS256' }))}.${b64u(
    JSON.stringify({ 'cognito:groups': [], exp: Math.floor(Date.now() / 1000) + 3600 })
  )}.sig`;
  const unknownGroupJwt = `${b64u(JSON.stringify({ alg: 'RS256' }))}.${b64u(
    JSON.stringify({ 'cognito:groups': ['Engineering'], exp: Math.floor(Date.now() / 1000) + 3600 })
  )}.sig`;
  assert.equal(resolveCognitoRole(noGroupJwt), null);
  assert.equal(resolveCognitoRole(unknownGroupJwt), null);

  const expiredJwt = `${b64u(JSON.stringify({ alg: 'RS256' }))}.${b64u(
    JSON.stringify({ 'cognito:groups': ['FinOps'], exp: Math.floor(Date.now() / 1000) - 10 })
  )}.sig`;
  assert.equal(isJwtExpired(expiredJwt), true);
  assert.equal(parseJwtPayload('not.a.valid!base64'), null);
  assert.deepEqual(parseJwtGroups('invalid'), []);

  // Mock global fetch temporarily to test /config.json on localhost vs deployed hostname vs 500
  const origFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () => new Response('Not found', { status: 404 });
    resetRuntimeConfigCache();
    const local404 = await loadRuntimeConfig({ force: true, hostname: 'localhost' });
    assert.equal(local404.mode, 'local');
    assert.equal(local404.configError, null);

    resetRuntimeConfigCache();
    const prod404 = await loadRuntimeConfig({ force: true, hostname: 'd123.cloudfront.net' });
    assert.equal(prod404.mode, 'error');
    assert.match(prod404.configError, /Missing \/config\.json/);

    globalThis.fetch = async () => new Response('Server error', { status: 500 });
    resetRuntimeConfigCache();
    const err500 = await loadRuntimeConfig({ force: true, hostname: 'localhost' });
    assert.equal(err500.mode, 'error');
    assert.match(err500.configError, /HTTP 500/);

    globalThis.fetch = async () =>
      new Response(JSON.stringify({ mode: 'aws', apiBaseUrl: 'https://api.example.com/' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    resetRuntimeConfigCache();
    const awsOk = await loadRuntimeConfig({ force: true, hostname: 'd123.cloudfront.net' });
    assert.equal(awsOk.mode, 'aws');
    assert.equal(awsOk.apiBaseUrl, 'https://api.example.com');
  } finally {
    globalThis.fetch = origFetch;
    resetRuntimeConfigCache();
  }
});

// AUD-05: AbortController cancellation returns ApiError with isAborted=true cleanly
test('Aborted requests raise ApiError with isAborted=true', async () => {
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(
    () => getProjects('viewer-token', { baseUrl: 'http://127.0.0.1:8080', signal: controller.signal }),
    (err) => err instanceof ApiError && err.isAborted
  );
});

// AUD-06: validateStoredSession rejects expired AWS JWTs, incompatible modes, and missing groups
test('validateStoredSession enforces JWT validity and runtime mode compatibility', () => {
  const b64u = (obj) => Buffer.from(JSON.stringify(obj), 'utf-8').toString('base64url');
  const validAwsToken = `${b64u({ alg: 'RS256' })}.${b64u({
    email: 'lead@example.edu',
    'cognito:groups': ['FinOps'],
    exp: Math.floor(Date.now() / 1000) + 3600,
  })}.sig`;
  const expiredAwsToken = `${b64u({ alg: 'RS256' })}.${b64u({
    email: 'lead@example.edu',
    'cognito:groups': ['FinOps'],
    exp: Math.floor(Date.now() / 1000) - 60,
  })}.sig`;

  const restored = validateStoredSession(
    { signedIn: true, email: 'lead@example.edu', role: 'FinOps', token: validAwsToken, mode: 'aws' },
    'aws'
  );
  assert.equal(restored.signedIn, true);
  assert.equal(restored.role, 'FinOps');

  assert.deepEqual(
    validateStoredSession({ signedIn: true, token: expiredAwsToken, mode: 'aws' }, 'aws'),
    DEFAULT_AUTH
  );
  assert.deepEqual(
    validateStoredSession(
      { signedIn: true, role: 'FinOps', token: 'finops-token', mode: 'local' },
      'aws'
    ),
    DEFAULT_AUTH
  );
  assert.deepEqual(
    validateStoredSession({ signedIn: true, token: validAwsToken, mode: 'aws' }, 'error'),
    DEFAULT_AUTH
  );
  assert.deepEqual(
    validateStoredSession(
      { signedIn: true, role: 'FinOps', token: 'viewer-token', mode: 'local' },
      'local'
    ),
    DEFAULT_AUTH
  );
});

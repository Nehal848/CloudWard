/**
 * Centralized CloudWard API integration layer.
 * Supports both local Token auth (relative /api routes via Python server or Vite proxy)
 * and AWS API Gateway + Cognito JWT mode via runtime /config.json.
 */

const DEFAULT_TIMEOUT_MS = 15000;
const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '::1', '[::1]']);

export class ApiError extends Error {
  constructor(message, { status = 0, code = 'API_ERROR', details = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }

  get isAuthError() {
    return this.status === 401 || this.status === 403;
  }

  get isNetworkError() {
    return this.status === 0 && (this.code === 'NETWORK_ERROR' || this.code === 'TIMEOUT');
  }

  get isAborted() {
    return this.code === 'ABORTED';
  }
}

let cachedConfig = null;

export function isLocalHostname(hostname = undefined) {
  const target =
    hostname !== undefined
      ? hostname
      : typeof window !== 'undefined' && window.location
      ? window.location.hostname
      : '127.0.0.1';
  return LOCAL_HOSTS.has(String(target || '').toLowerCase());
}

/**
 * Load optional runtime /config.json for AWS CloudFront + API Gateway deployments.
 * Permits implicit local fallback ONLY when /config.json returns 404 on a local dev host.
 * Deployed hostnames or 5xx responses surface an explicit configuration error.
 */
export async function loadRuntimeConfig({ force = false, hostname = undefined } = {}) {
  if (cachedConfig && !force) return cachedConfig;
  const localHost = isLocalHostname(hostname);

  try {
    const res = await fetch('/config.json', { cache: 'no-store' });
    if (res.ok) {
      let cfg;
      try {
        cfg = await res.json();
      } catch {
        cachedConfig = {
          mode: 'error',
          apiBaseUrl: '',
          configError: 'Runtime /config.json contains invalid JSON.',
        };
        return cachedConfig;
      }
      if (cfg && typeof cfg === 'object') {
        const mode = String(cfg.mode || (cfg.apiBaseUrl ? 'aws' : '')).toLowerCase();
        if (mode === 'local') {
          cachedConfig = {
            mode: 'local',
            apiBaseUrl: String(cfg.apiBaseUrl || '').replace(/\/+$/, ''),
            configError: null,
          };
          return cachedConfig;
        }
        if (cfg.apiBaseUrl) {
          cachedConfig = {
            mode: mode || 'aws',
            apiBaseUrl: String(cfg.apiBaseUrl).replace(/\/+$/, ''),
            configError: null,
          };
          return cachedConfig;
        }
      }
      cachedConfig = {
        mode: 'error',
        apiBaseUrl: '',
        configError: 'Runtime /config.json is missing required apiBaseUrl.',
      };
      return cachedConfig;
    }

    if (res.status === 404 && localHost) {
      cachedConfig = { mode: 'local', apiBaseUrl: '', configError: null };
      return cachedConfig;
    }

    cachedConfig = {
      mode: 'error',
      apiBaseUrl: '',
      configError:
        res.status === 404
          ? 'Missing /config.json runtime configuration for deployed environment.'
          : `Failed to load /config.json (HTTP ${res.status}).`,
    };
    return cachedConfig;
  } catch (err) {
    if (localHost) {
      cachedConfig = { mode: 'local', apiBaseUrl: '', configError: null };
      return cachedConfig;
    }
    cachedConfig = {
      mode: 'error',
      apiBaseUrl: '',
      configError: `Unable to fetch /config.json: ${err?.message || 'network error'}.`,
    };
    return cachedConfig;
  }
}

export function resetRuntimeConfigCache() {
  cachedConfig = null;
}

export function parseJwtPayload(token) {
  try {
    const parts = String(token || '').trim().split('.');
    if (parts.length !== 3 || !parts[1]) return null;
    const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
    const padLen = (4 - (base64.length % 4)) % 4;
    const padded = base64 + '='.repeat(padLen);
    const binary = atob(padded);
    const bytes = Uint8Array.from(binary, (ch) => ch.charCodeAt(0));
    const jsonText = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
    const parsed = JSON.parse(jsonText);
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

export function parseJwtGroups(token) {
  const payload = parseJwtPayload(token);
  const rawGroups = payload?.['cognito:groups'];
  if (Array.isArray(rawGroups)) {
    return rawGroups.map((g) => String(g).trim()).filter(Boolean);
  }
  if (typeof rawGroups === 'string') {
    return rawGroups
      .replace(/^\[|\]$/g, '')
      .split(/[\s,]+/)
      .map((g) => g.replace(/^['"]|['"]$/g, '').trim())
      .filter(Boolean);
  }
  return [];
}

export function resolveCognitoRole(token) {
  const groups = parseJwtGroups(token);
  if (groups.includes('FinOps')) return 'FinOps';
  if (groups.includes('Viewer')) return 'Viewer';
  return null;
}

export function isJwtExpired(token) {
  const payload = parseJwtPayload(token);
  if (!payload) return true;
  if (typeof payload.exp !== 'number') return false;
  return payload.exp * 1000 <= Date.now();
}

function assertObject(value, label) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    throw new ApiError(`Invalid ${label} response: expected JSON object.`, {
      code: 'INVALID_RESPONSE',
      details: value,
    });
  }
  return value;
}

function assertArrayField(obj, field, label) {
  assertObject(obj, label);
  if (!Array.isArray(obj[field])) {
    throw new ApiError(`Invalid ${label} response: missing '${field}' list.`, {
      code: 'INVALID_RESPONSE',
      details: obj,
    });
  }
  return obj;
}

async function apiRequest(
  path,
  {
    method = 'GET',
    token = '',
    body = undefined,
    requireAuth = true,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    baseUrl = undefined,
    signal = undefined,
  } = {}
) {
  let resolvedBase = baseUrl;
  if (resolvedBase === undefined) {
    const cfg = await loadRuntimeConfig();
    if (cfg.mode === 'error') {
      throw new ApiError(cfg.configError || 'Runtime configuration error.', {
        status: 0,
        code: 'CONFIG_ERROR',
      });
    }
    resolvedBase = cfg.apiBaseUrl;
  }

  const cleanToken = String(token || '').trim();
  if (requireAuth && !cleanToken) {
    throw new ApiError('Authentication token missing. Sign in to access CloudWard.', {
      status: 401,
      code: 'UNAUTHORIZED',
    });
  }

  const url = `${String(resolvedBase || '').replace(/\/+$/, '')}${path}`;

  const headers = {};
  if (cleanToken) {
    headers.Authorization = `Bearer ${cleanToken}`;
  }
  let payloadBody;
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    payloadBody = JSON.stringify(body);
  }

  const controller = new AbortController();
  let timedOut = false;
  const onExternalAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) {
      throw new ApiError('Request cancelled.', { code: 'ABORTED' });
    }
    signal.addEventListener('abort', onExternalAbort, { once: true });
  }
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  let res;
  try {
    res = await fetch(url, {
      method,
      headers,
      body: payloadBody,
      signal: controller.signal,
    });
  } catch (err) {
    if (err?.name === 'AbortError') {
      if (timedOut) {
        throw new ApiError(`Request timed out after ${Math.round(timeoutMs / 1000)}s.`, {
          status: 0,
          code: 'TIMEOUT',
        });
      }
      throw new ApiError('Request cancelled.', { status: 0, code: 'ABORTED' });
    }
    throw new ApiError(
      'Unable to reach the CloudWard API server. Verify python scripts/serve.py is running.',
      { status: 0, code: 'NETWORK_ERROR', details: err?.message }
    );
  } finally {
    clearTimeout(timer);
    if (signal) {
      signal.removeEventListener('abort', onExternalAbort);
    }
  }

  const rawText = await res.text();
  let parsed = null;
  if (rawText) {
    try {
      parsed = JSON.parse(rawText);
    } catch {
      if (res.ok) {
        throw new ApiError(`Expected JSON response from ${path}, received invalid body.`, {
          status: res.status,
          code: 'INVALID_RESPONSE',
        });
      }
    }
  }

  if (!res.ok) {
    const serverMsg = parsed && typeof parsed === 'object' ? parsed.error || parsed.message : '';
    if (res.status === 401) {
      throw new ApiError(
        serverMsg || 'Unauthorized (401): token is missing, invalid, or expired.',
        { status: 401, code: 'UNAUTHORIZED', details: parsed }
      );
    }
    if (res.status === 403) {
      throw new ApiError(
        serverMsg || 'Forbidden (403): FinOps role is required for write actions.',
        { status: 403, code: 'FORBIDDEN', details: parsed }
      );
    }
    if (res.status === 404) {
      throw new ApiError(serverMsg || `Resource not found (${path}).`, {
        status: 404,
        code: 'NOT_FOUND',
        details: parsed,
      });
    }
    if (res.status === 400) {
      throw new ApiError(serverMsg || 'Bad request (400). Check input values.', {
        status: 400,
        code: 'VALIDATION_ERROR',
        details: parsed,
      });
    }
    throw new ApiError(serverMsg || `Backend error (HTTP ${res.status}).`, {
      status: res.status,
      code: 'SERVER_ERROR',
      details: parsed,
    });
  }

  return parsed;
}

export async function getHealth(options = {}) {
  const data = await apiRequest('/api/health', { ...options, requireAuth: false });
  return assertObject(data, 'health');
}

export async function getProjects(token, options = {}) {
  const data = await apiRequest('/api/projects', { ...options, token });
  return assertArrayField(data, 'projects', 'projects');
}

export async function getBudgets(token, options = {}) {
  const data = await apiRequest('/api/budgets', { ...options, token });
  return assertArrayField(data, 'budgets', 'budgets');
}

export async function createBudget(token, payload, options = {}) {
  const data = await apiRequest('/api/budgets', {
    ...options,
    method: 'POST',
    token,
    body: payload,
  });
  return data;
}

export async function updateBudget(token, projectId, payload, options = {}) {
  const data = await apiRequest(`/api/budgets/${encodeURIComponent(projectId)}`, {
    ...options,
    method: 'PUT',
    token,
    body: payload,
  });
  const obj = assertObject(data, 'budget update');
  if (!obj.project_id || typeof obj.monthly_budget !== 'number') {
    throw new ApiError('Unexpected budget response returned by server.', {
      code: 'INVALID_RESPONSE',
      details: obj,
    });
  }
  return obj;
}

export async function runCheck(token, asOf, options = {}) {
  const query = asOf ? `?as_of=${encodeURIComponent(asOf)}` : '';
  const data = await apiRequest(`/api/run-check${query}`, {
    ...options,
    method: 'POST',
    token,
  });
  const obj = assertArrayField(data, 'projects', 'run-check');
  assertObject(obj.metrics, 'run-check metrics');
  return obj;
}

export async function getAlerts(token, options = {}) {
  const data = await apiRequest('/api/alerts', { ...options, token });
  return assertArrayField(data, 'alerts', 'alerts');
}

export async function getSummary(token, alertId, options = {}) {
  const data = await apiRequest(`/api/summaries/${encodeURIComponent(alertId)}`, {
    ...options,
    token,
  });
  const obj = assertObject(data, 'summary');
  if (!obj.id || !obj.project_id) {
    throw new ApiError('Invalid summary response: missing identifier fields.', {
      code: 'INVALID_RESPONSE',
      details: obj,
    });
  }
  return obj;
}

export async function getAnomalies(token, options = {}) {
  const data = await apiRequest('/api/anomalies', { ...options, token });
  const obj = assertObject(data, 'anomalies');
  assertObject(obj.current ?? {}, 'anomalies.current');
  if (obj.history !== undefined && !Array.isArray(obj.history)) {
    throw new ApiError("Invalid anomalies response: 'history' must be a list.", {
      code: 'INVALID_RESPONSE',
      details: obj,
    });
  }
  return {
    current: obj.current || {},
    history: obj.history || [],
  };
}

export async function getRecommendations(token, options = {}) {
  const data = await apiRequest('/api/recommendations', { ...options, token });
  return assertArrayField(data, 'recommendations', 'recommendations');
}

export async function updateRecommendationStatus(token, recId, status, note = '', options = {}) {
  const data = await apiRequest(`/api/recommendations/${encodeURIComponent(recId)}`, {
    ...options,
    method: 'PUT',
    token,
    body: { status, note },
  });
  const obj = assertObject(data, 'recommendation update');
  if (!obj.recommendation_id || !obj.status) {
    throw new ApiError('Invalid recommendation update response.', {
      code: 'INVALID_RESPONSE',
      details: obj,
    });
  }
  return obj;
}

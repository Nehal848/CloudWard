import { isJwtExpired, parseJwtPayload, resolveCognitoRole } from '../api/client.js';

export const ROLE_TOKENS = {
  FinOps: 'finops-token',
  Viewer: 'viewer-token',
};

export const DEFAULT_AUTH = {
  signedIn: false,
  email: '',
  role: 'Viewer',
  token: '',
  mode: 'local',
};

/**
 * Pure session restoration helper validating expiry, JWT structure/groups,
 * and compatibility with the active runtime mode.
 */
export function validateStoredSession(parsed, expectedRuntimeMode = null) {
  if (!parsed || typeof parsed !== 'object' || !parsed.signedIn || !parsed.token) {
    return DEFAULT_AUTH;
  }
  const storedMode = parsed.mode === 'aws' ? 'aws' : 'local';
  if (expectedRuntimeMode === 'error') {
    return DEFAULT_AUTH;
  }
  if (expectedRuntimeMode && storedMode !== expectedRuntimeMode) {
    return DEFAULT_AUTH;
  }
  const token = String(parsed.token).trim();
  if (storedMode === 'aws') {
    const payload = parseJwtPayload(token);
    if (!payload || isJwtExpired(token)) {
      return DEFAULT_AUTH;
    }
    const role = resolveCognitoRole(token);
    if (!role) {
      return DEFAULT_AUTH;
    }
    return {
      signedIn: true,
      email: String(payload.email || payload.username || parsed.email || 'cognito-user').trim(),
      role,
      token,
      mode: 'aws',
    };
  }
  const localRole = parsed.role === 'FinOps' ? 'FinOps' : parsed.role === 'Viewer' ? 'Viewer' : null;
  if (!localRole || token !== ROLE_TOKENS[localRole]) {
    return DEFAULT_AUTH;
  }
  return {
    signedIn: true,
    email: String(parsed.email || ''),
    role: localRole,
    token,
    mode: 'local',
  };
}

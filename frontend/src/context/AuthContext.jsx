import { createContext, useContext, useEffect, useState } from 'react';
import {
  isJwtExpired,
  loadRuntimeConfig,
  parseJwtPayload,
  resolveCognitoRole,
} from '../api/client';
import {
  DEFAULT_AUTH,
  ROLE_TOKENS,
  validateStoredSession,
} from '../utils/sessionValidation';

const STORAGE_KEY = 'cloudward_auth';
const LEGACY_STORAGE_KEY = 'burnwatch_auth';

const AuthContext = createContext(null);

function readInitialAuth() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY) || localStorage.getItem(LEGACY_STORAGE_KEY);
    if (!saved) return DEFAULT_AUTH;
    const restored = validateStoredSession(JSON.parse(saved));
    if (!restored.signedIn) {
      localStorage.removeItem(STORAGE_KEY);
      localStorage.removeItem(LEGACY_STORAGE_KEY);
    }
    return restored;
  } catch {
    return DEFAULT_AUTH;
  }
}

export function AuthProvider({ children }) {
  const [auth, setAuth] = useState(readInitialAuth);
  const [runtimeMode, setRuntimeMode] = useState('local');
  const [configError, setConfigError] = useState(null);

  useEffect(() => {
    let active = true;
    loadRuntimeConfig().then((cfg) => {
      if (!active) return;
      const mode = cfg.mode === 'aws' ? 'aws' : cfg.mode === 'error' ? 'error' : 'local';
      setRuntimeMode(mode);
      setConfigError(cfg.configError || null);
      setAuth((prev) => {
        const validated = validateStoredSession(prev, mode);
        if (!validated.signedIn && prev.signedIn) {
          try {
            localStorage.removeItem(STORAGE_KEY);
          } catch {
            // Ignore storage errors
          }
        }
        return validated;
      });
    });
    return () => {
      active = false;
    };
  }, []);

  function persist(next) {
    setAuth(next);
    // Prototype note: production AWS deployments should migrate to Cognito Hosted UI
    // Authorization Code + PKCE instead of persisting bearer tokens in localStorage.
    try {
      if (next.signedIn) {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      } else {
        localStorage.removeItem(STORAGE_KEY);
      }
      localStorage.removeItem(LEGACY_STORAGE_KEY);
    } catch {
      // Ignore storage errors
    }
  }

  function login({ email, role, jwtToken = '' }) {
    if (runtimeMode === 'error') {
      throw new Error(configError || 'Runtime configuration error prevents authentication.');
    }
    const cleanJwt = String(jwtToken || '').trim();
    if (runtimeMode === 'aws' || cleanJwt) {
      const payload = parseJwtPayload(cleanJwt);
      if (!payload) {
        throw new Error('Invalid Cognito JWT format.');
      }
      if (isJwtExpired(cleanJwt)) {
        throw new Error('The Cognito JWT token is expired.');
      }
      const derivedRole = resolveCognitoRole(cleanJwt);
      if (!derivedRole) {
        throw new Error('Cognito JWT must belong to the FinOps or Viewer group.');
      }
      persist({
        signedIn: true,
        email: String(payload.email || payload.username || email || 'cognito-user').trim(),
        role: derivedRole,
        token: cleanJwt,
        mode: 'aws',
      });
      return;
    }

    const cleanRole = role === 'FinOps' ? 'FinOps' : 'Viewer';
    persist({
      signedIn: true,
      email: String(email || '').trim(),
      role: cleanRole,
      token: ROLE_TOKENS[cleanRole],
      mode: 'local',
    });
  }

  function logout() {
    persist(DEFAULT_AUTH);
  }

  function switchLocalRole(nextRole) {
    if (runtimeMode !== 'local') return;
    const cleanRole = nextRole === 'FinOps' ? 'FinOps' : 'Viewer';
    persist({
      signedIn: true,
      email: auth.email || (cleanRole === 'FinOps' ? 'finops.lead@campuslab.edu' : 'viewer@campuslab.edu'),
      role: cleanRole,
      token: ROLE_TOKENS[cleanRole],
      mode: 'local',
    });
  }

  const isFinOps = auth.signedIn && auth.role === 'FinOps';

  return (
    <AuthContext.Provider
      value={{ auth, runtimeMode, configError, isFinOps, login, logout, switchLocalRole }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return ctx;
}

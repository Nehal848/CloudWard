import { createContext, useContext, useEffect, useState } from 'react';
import {
  isJwtExpired,
  loadRuntimeConfig,
  parseJwtGroups,
  parseJwtPayload,
} from '../api/client';

const STORAGE_KEY = 'cloudward_auth';
const LEGACY_STORAGE_KEY = 'burnwatch_auth';

const ROLE_TOKENS = {
  FinOps: 'finops-token',
  Viewer: 'viewer-token',
};

const DEFAULT_AUTH = {
  signedIn: false,
  email: '',
  role: 'Viewer',
  token: '',
  mode: 'local',
};

const AuthContext = createContext(null);

function readInitialAuth() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY) || localStorage.getItem(LEGACY_STORAGE_KEY);
    if (!saved) return DEFAULT_AUTH;
    const parsed = JSON.parse(saved);
    if (!parsed || typeof parsed !== 'object' || !parsed.signedIn || !parsed.token) {
      return DEFAULT_AUTH;
    }
    return {
      signedIn: true,
      email: String(parsed.email || ''),
      role: parsed.role === 'FinOps' ? 'FinOps' : 'Viewer',
      token: String(parsed.token),
      mode: parsed.mode === 'aws' ? 'aws' : 'local',
    };
  } catch {
    return DEFAULT_AUTH;
  }
}

export function AuthProvider({ children }) {
  const [auth, setAuth] = useState(readInitialAuth);
  const [runtimeMode, setRuntimeMode] = useState('local');

  useEffect(() => {
    let active = true;
    loadRuntimeConfig().then((cfg) => {
      if (active) setRuntimeMode(cfg.mode === 'aws' ? 'aws' : 'local');
    });
    return () => {
      active = false;
    };
  }, []);

  function persist(next) {
    setAuth(next);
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
    const cleanJwt = String(jwtToken || '').trim();
    if (cleanJwt) {
      if (isJwtExpired(cleanJwt)) {
        throw new Error('The Cognito JWT token is expired.');
      }
      const payload = parseJwtPayload(cleanJwt);
      if (!payload) {
        throw new Error('Invalid Cognito JWT format.');
      }
      const groups = parseJwtGroups(cleanJwt);
      const derivedRole = groups.includes('FinOps') ? 'FinOps' : 'Viewer';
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
    if (runtimeMode === 'aws') return;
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
    <AuthContext.Provider value={{ auth, runtimeMode, isFinOps, login, logout, switchLocalRole }}>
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

import { createContext, useContext, useState } from 'react';

const STORAGE_KEY = 'burnwatch_auth';

const ROLE_TOKENS = {
  FinOps: 'finops-token',
  Viewer: 'viewer-token',
};

const DEFAULT_AUTH = {
  signedIn: false,
  email: 'finops.lead@campuslab.edu',
  role: 'FinOps',
  token: 'finops-token',
};

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [auth, setAuth] = useState(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      return saved ? JSON.parse(saved) : DEFAULT_AUTH;
    } catch {
      return DEFAULT_AUTH;
    }
  });

  function login({ email, role }) {
    const cleanRole = role === 'Viewer' ? 'Viewer' : 'FinOps';
    const next = {
      signedIn: true,
      email: email.trim(),
      role: cleanRole,
      token: ROLE_TOKENS[cleanRole],
    };
    setAuth(next);
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      // Ignore storage errors
    }
  }

  function logout() {
    const next = { ...DEFAULT_AUTH, signedIn: false };
    setAuth(next);
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch {
      // Ignore storage errors
    }
  }

  return (
    <AuthContext.Provider value={{ auth, login, logout }}>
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

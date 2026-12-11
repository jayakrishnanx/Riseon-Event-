import React, { createContext, useContext, useEffect, useState } from "react";
import {
  api,
  clearAuth,
  getStoredToken,
  getStoredUsername,
  saveAuth,
  setCachedData,
  setOnUnauthorized,
} from "../api/client";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [token, setToken] = useState(() => getStoredToken());
  const [username, setUsername] = useState(() => getStoredUsername());

  const signOut = () => {
    clearAuth();
    setToken(null);
    setUsername(null);
  };

  useEffect(() => {
    setOnUnauthorized(signOut);
    return () => setOnUnauthorized(null);
  }, []);

  const updateSession = (newToken, newUsername) => {
    saveAuth(newToken, newUsername);
    setToken(newToken);
    setUsername(newUsername);
  };

  const signIn = async (user, password) => {
    const res = await api.login(user.trim(), password);
    if (res.dashboard) {
      setCachedData("dashboard", res.dashboard);
    }
    updateSession(res.access_token, res.username);
  };

  return (
    <AuthContext.Provider
      value={{ token, username, signIn, signOut, updateSession }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

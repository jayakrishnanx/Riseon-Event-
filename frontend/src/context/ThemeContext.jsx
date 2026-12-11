import React, { createContext, useContext, useEffect, useState } from "react";

const THEME_STORAGE_KEY = "riseon_theme_v1";

export const THEME_MODES = [
  { id: "light", label: "Light" },
  { id: "dark", label: "Dark" },
];

export const THEME_ACCENTS = [
  { id: "indigo", label: "Indigo", color: "#635bff" },
  { id: "emerald", label: "Emerald", color: "#10b981" },
  { id: "coral", label: "Sunset", color: "#f97316" },
  { id: "blue", label: "Ocean", color: "#0ea5e9" },
  { id: "rose", label: "Rose", color: "#e11d48" },
];

const DEFAULT_THEME = { mode: "light", accent: "indigo" };

function readSavedTheme() {
  if (typeof window === "undefined") return DEFAULT_THEME;
  try {
    const raw = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (!raw) return DEFAULT_THEME;
    const parsed = JSON.parse(raw);
    const validMode = THEME_MODES.some((m) => m.id === parsed?.mode)
      ? parsed.mode
      : DEFAULT_THEME.mode;
    const validAccent = THEME_ACCENTS.some((a) => a.id === parsed?.accent)
      ? parsed.accent
      : DEFAULT_THEME.accent;
    return { mode: validMode, accent: validAccent };
  } catch {
    return DEFAULT_THEME;
  }
}

function applyThemeToDocument({ mode, accent }) {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.setAttribute("data-theme", mode);
  root.setAttribute("data-accent", accent);
  const metaTheme = document.querySelector('meta[name="theme-color"]');
  if (metaTheme) {
    metaTheme.setAttribute("content", mode === "dark" ? "#0f1420" : "#1D2A3A");
  }
}

// Apply immediately on module load to avoid light/dark flash on startup
applyThemeToDocument(readSavedTheme());

const ThemeContext = createContext(null);

export function ThemeProvider({ children }) {
  const [theme, setTheme] = useState(readSavedTheme);

  useEffect(() => {
    applyThemeToDocument(theme);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, JSON.stringify(theme));
    } catch {
      // Ignore storage quota errors
    }
  }, [theme]);

  const setMode = (mode) => {
    if (!THEME_MODES.some((m) => m.id === mode)) return;
    setTheme((prev) => ({ ...prev, mode }));
  };

  const setAccent = (accent) => {
    if (!THEME_ACCENTS.some((a) => a.id === accent)) return;
    setTheme((prev) => ({ ...prev, accent }));
  };

  return (
    <ThemeContext.Provider
      value={{
        mode: theme.mode,
        accent: theme.accent,
        setMode,
        setAccent,
      }}
    >
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme() {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used inside ThemeProvider");
  return ctx;
}

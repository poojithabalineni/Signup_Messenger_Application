import { createContext, useCallback, useContext, useEffect, useState } from "react";

const THEME_KEY = "lan_theme";
const ThemeContext = createContext({ dark: true, toggleTheme: () => {}, setDark: () => {} });

export function useTheme() {
  return useContext(ThemeContext);
}

/**
 * Single centralized theme provider shared across Login, Signup, Recovery,
 * and the authenticated Messenger Dashboard. Persists to localStorage (`lan_theme`).
 */
export function ThemeProvider({ children }) {
  const [dark, setDarkState] = useState(() => {
    try {
      return localStorage.getItem(THEME_KEY) !== "light";
    } catch {
      return true;
    }
  });

  useEffect(() => {
    const mode = dark ? "dark" : "light";
    document.documentElement.dataset.theme = mode;
    document.documentElement.style.colorScheme = mode;
    try {
      localStorage.setItem(THEME_KEY, mode);
    } catch {
      /* ignore storage quota errors */
    }
  }, [dark]);

  const setDark = useCallback((value) => {
    setDarkState((prev) => (typeof value === "function" ? value(prev) : Boolean(value)));
  }, []);

  const toggleTheme = useCallback(() => {
    setDarkState((prev) => !prev);
  }, []);

  return (
    <ThemeContext.Provider value={{ dark, setDark, toggleTheme }}>
      {children}
    </ThemeContext.Provider>
  );
}

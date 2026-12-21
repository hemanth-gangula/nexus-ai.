"use client";

import { useEffect, useState } from "react";

export type Theme = "light" | "dark";
const KEY = "nexus-theme";
const EVENT = "nexus-theme-change";

/** Runs before React (inline in <head>) so the page never flashes the wrong theme. */
export const THEME_INIT_SCRIPT = `(function(){try{var t=localStorage.getItem("${KEY}");if(t==="dark"){document.documentElement.classList.add("dark")}}catch(e){}})();`;

function current(): Theme {
  if (typeof document === "undefined") return "light";
  return document.documentElement.classList.contains("dark") ? "dark" : "light";
}

export function setTheme(theme: Theme) {
  document.documentElement.classList.toggle("dark", theme === "dark");
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    /* private mode - theme just won't persist */
  }
  window.dispatchEvent(new Event(EVENT));
}

export function useTheme(): [Theme, (t: Theme) => void] {
  // Start as "light" on both server and first client render (no hydration
  // mismatch), then sync with the class the init script already applied.
  const [theme, setState] = useState<Theme>("light");
  useEffect(() => {
    const sync = () => setState(current());
    sync();
    window.addEventListener(EVENT, sync);
    return () => window.removeEventListener(EVENT, sync);
  }, []);
  return [theme, setTheme];
}

"use client";

import { useEffect, useState } from "react";

export type Theme = "light" | "dark";
const KEY = "nexus-theme";
const EVENT = "nexus-theme-change";

/** Runs before React (inline in <head>) so the page never flashes the wrong
 * theme. Dark is the default: <html> is rendered with class="dark", and this
 * only removes it for someone who chose light. */
export const THEME_INIT_SCRIPT = `(function(){try{if(localStorage.getItem("${KEY}")==="light"){document.documentElement.classList.remove("dark")}}catch(e){}})();`;

function current(): Theme {
  if (typeof document === "undefined") return "dark";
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
  // Start as "dark" (the default) on both server and first client render, so
  // there's no hydration mismatch, then sync with the class actually applied.
  const [theme, setState] = useState<Theme>("dark");
  useEffect(() => {
    const sync = () => setState(current());
    sync();
    window.addEventListener(EVENT, sync);
    return () => window.removeEventListener(EVENT, sync);
  }, []);
  return [theme, setTheme];
}

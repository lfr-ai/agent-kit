// Light, dark or system color scheme. The choice is a display preference, so it
// may persist in localStorage; it never holds user or session data. "system"
// clears the override, so styles.css follows prefers-color-scheme live.
import { type ChangeEvent, type ReactElement, useId, useState } from "react";

export const THEME_STORAGE_KEY = "theme";
export const THEMES = ["light", "dark", "system"] as const;
export type Theme = (typeof THEMES)[number];

const DEFAULT_THEME: Theme = "system";
const THEME_ATTRIBUTE = "data-theme";
const LABELS: Readonly<Record<Theme, string>> = {
  light: "Light",
  dark: "Dark",
  system: "System",
};

function isTheme(value: unknown): value is Theme {
  return THEMES.some((theme) => theme === value);
}

export function readTheme(): Theme {
  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    return isTheme(stored) ? stored : DEFAULT_THEME;
  } catch {
    // Storage can be disabled by browser policy; follow the system instead.
    return DEFAULT_THEME;
  }
}

/** Sets or clears the data-theme override that styles.css keys color-scheme on. */
export function applyTheme(theme: Theme): void {
  if (theme === "system") {
    document.documentElement.removeAttribute(THEME_ATTRIBUTE);
  } else {
    document.documentElement.setAttribute(THEME_ATTRIBUTE, theme);
  }
}

export function ThemeToggle(): ReactElement {
  const [theme, setTheme] = useState<Theme>(readTheme);
  const id = useId();

  const onChange = (event: ChangeEvent<HTMLSelectElement>) => {
    const next = event.target.value;
    if (!isTheme(next)) {
      return;
    }
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch {
      // Keep the choice for this page when storage is unavailable.
    }
    applyTheme(next);
    setTheme(next);
  };

  return (
    <div>
      <label htmlFor={id} className="visually-hidden">
        Color theme
      </label>
      <select id={id} className="select" value={theme} onChange={onChange}>
        {THEMES.map((option) => (
          <option key={option} value={option}>
            {LABELS[option]}
          </option>
        ))}
      </select>
    </div>
  );
}

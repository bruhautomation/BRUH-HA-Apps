'use client';

import { useState } from 'react';
import { Monitor, Sun, Cloud, Moon } from 'lucide-react';
import { createClient } from '@/lib/db/client';
import type { AppSettings, ThemeMode } from '@/lib/database.types';

// 'medium' is the stored name of the grey theme; a person reads it as Dim.
const MODES: { id: ThemeMode; label: string; Icon: typeof Sun }[] = [
  { id: 'auto', label: 'Auto', Icon: Monitor },
  { id: 'light', label: 'Light', Icon: Sun },
  { id: 'medium', label: 'Dim', Icon: Cloud },
  { id: 'dark', label: 'Dark', Icon: Moon },
];

function applyTheme(s: Pick<AppSettings, 'theme_mode' | 'figures'>) {
  const root = document.documentElement;
  root.classList.add('theme-switching');
  root.setAttribute('data-theme-mode', s.theme_mode);
  const eff =
    s.theme_mode === 'auto'
      ? window.matchMedia('(prefers-color-scheme: dark)').matches
        ? 'dark'
        : 'light'
      : s.theme_mode;
  root.setAttribute('data-theme', eff);
  root.setAttribute('data-figs', s.figures);
  requestAnimationFrame(() => root.classList.remove('theme-switching'));
}

/**
 * The theme choice: in the sidebar's foot on a wide screen and in Settings.
 * A phone's header does not carry it (it is set once, and took half the
 * header); there the gear leads to Settings. The chosen theme always shows its
 * name, so a person can see why the page looks the way it does;
 * `labels="all"` (Settings, where there is room) names every choice.
 */
export function ThemeSwitcher({
  settings,
  labels = 'selected',
}: {
  settings: AppSettings;
  labels?: 'selected' | 'all';
}) {
  const [pref, setPref] = useState(settings);

  function update(patch: Partial<AppSettings>) {
    const next = { ...pref, ...patch };
    setPref(next);
    applyTheme(next);
    // Persist (best-effort — UI already reflects the change).
    const supabase = createClient();
    void supabase
      .from('app_settings')
      .update({ ...patch, updated_at: new Date().toISOString() })
      .eq('id', 1)
      // A query builder runs when it is awaited or .then()'d, never before —
      // a bare `void` on it saved nothing.
      .then(({ error }) => {
        if (error) console.error('Saving the theme failed:', error);
      });
  }

  return (
    <div
      className={`mode-seg${labels === 'all' ? ' labeled' : ''}`}
      role="group"
      aria-label="Theme"
    >
      {MODES.map(({ id, label, Icon }) => {
        const on = pref.theme_mode === id;
        const named = on || labels === 'all';
        return (
          <button
            key={id}
            type="button"
            className={on ? 'on' : ''}
            title={`${label} theme`}
            aria-label={`${label} theme`}
            aria-pressed={on}
            onClick={() => update({ theme_mode: id })}
          >
            <Icon className="size-4 shrink-0" aria-hidden="true" />
            {named && <span>{label}</span>}
          </button>
        );
      })}
    </div>
  );
}

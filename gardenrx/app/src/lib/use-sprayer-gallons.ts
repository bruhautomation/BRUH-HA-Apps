'use client';

import { useSyncExternalStore } from 'react';
import { SPRAYER } from '@/config/thresholds';
import { createClient } from '@/lib/db/client';

/**
 * The sprayer's tank size, from `app_settings`: the page carries it on
 * `<html data-sprayer-gallons>` (layout.tsx), so every device doses for the
 * same tank and a spray logged from Home Assistant is taken out of stock for
 * it. Earlier versions kept it in this browser alone, under KEY.
 */
const KEY = 'gardenrx:sprayer_gallons';
const CHANGED = 'gardenrx:sprayer_gallons_changed';

function subscribe(cb: () => void) {
  window.addEventListener(CHANGED, cb);
  return () => window.removeEventListener(CHANGED, cb);
}

function positive(raw: string | null | undefined): number | null {
  const n = raw ? parseFloat(raw) : NaN;
  return !isNaN(n) && n > 0 ? n : null;
}

function getSnapshot(): number {
  return (
    positive(document.documentElement.dataset.sprayerGallons) ??
    positive(window.localStorage.getItem(KEY)) ??
    SPRAYER.gallons
  );
}

function getServerSnapshot(): number {
  return SPRAYER.gallons;
}

// One save at a time, so typing "12" cannot store the 1 last.
let saving: Promise<unknown> = Promise.resolve();

/** Use this size from now on. Answers whether it was saved. */
function setSprayerGallons(n: number): Promise<boolean> {
  document.documentElement.dataset.sprayerGallons = String(n);
  window.dispatchEvent(new Event(CHANGED));
  const save = saving.then(async () => {
    const { error } = await createClient()
      .from('app_settings')
      .update({ sprayer_gallons: n, updated_at: new Date().toISOString() })
      .eq('id', 1);
    if (error) console.error('Saving the tank size failed:', error);
    else window.localStorage.removeItem(KEY);
    return !error;
  });
  saving = save;
  return save;
}

/** Hand the size this browser kept by itself to the server, once, if it has none. */
export function adoptLocalGallons(): void {
  const kept = positive(window.localStorage.getItem(KEY));
  if (kept == null) return;
  if (positive(document.documentElement.dataset.sprayerGallons) == null) {
    void setSprayerGallons(kept);
  } else {
    window.localStorage.removeItem(KEY);
  }
}

export function useSprayerGallons(): [number, (n: number) => Promise<boolean>] {
  const gallons = useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
  return [gallons, setSprayerGallons];
}

'use client';

import { useCallback, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { withBase } from '@/lib/base-path';

const EVERY_MS = 15 * 60_000;
const RETURN_MS = 60_000;

/**
 * Runs `read` when the screen is come back to, and every quarter of an hour
 * while it is shown: a tablet can stay on one screen for days. `read` has to
 * keep its identity between renders.
 */
export function useKeepFresh(read: () => void) {
  useEffect(() => {
    let last = Date.now();
    const after = (ms: number) => {
      if (document.hidden || Date.now() - last < ms) return;
      last = Date.now();
      read();
    };
    const back = () => after(RETURN_MS);
    const id = setInterval(() => after(EVERY_MS), 60_000);
    document.addEventListener('visibilitychange', back);
    return () => {
      clearInterval(id);
      document.removeEventListener('visibilitychange', back);
    };
  }, [read]);
}

/** Keeps the screen it is on current. */
export function KeepFresh() {
  const router = useRouter();
  const read = useCallback(() => {
    // Asked first: a refresh the app cannot answer (it is restarting) would
    // replace the screen with an error page.
    fetch(withBase('/api/health'))
      .then((r) => {
        if (r.ok) router.refresh();
      })
      .catch(() => {});
  }, [router]);
  useKeepFresh(read);
  return null;
}

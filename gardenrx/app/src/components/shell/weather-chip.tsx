'use client';

import { useCallback, useEffect, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { CloudSun } from 'lucide-react';
import {
  currentSprayReason,
  getCurrentSprayRating,
  sprayStateWords,
  type WeatherData,
} from '@/lib/weather';
import { withBase } from '@/lib/base-path';
import { useKeepFresh } from './keep-fresh';

/** Topbar weather pill — current temp/wind + spray rating and, when it is not
 *  good to spray, why, so the sky beside it is not read as the cause. Links to
 *  /weather.
 *  Computes the rating with the repo's existing logic (getCurrentSprayRating).
 *  It reads the server's one shared reading (`fetchWeather`) again on every
 *  screen change and with KeepFresh, so it shows what the page under it shows. */
export function WeatherChip() {
  const router = useRouter();
  const pathname = usePathname();
  const [wx, setWx] = useState<WeatherData | null>(null);
  const [reads, setReads] = useState(0);
  useKeepFresh(useCallback(() => setReads((n) => n + 1), []));

  useEffect(() => {
    let cancelled = false;
    fetch(withBase('/api/weather'))
      .then((r) => (r.ok ? r.json() : null))
      .then((d: WeatherData | null) => {
        if (!cancelled && d && d.current) setWx(d);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [pathname, reads]);

  if (!wx) return null;
  const rating = getCurrentSprayRating(wx.current, wx.hourly);
  const reason = currentSprayReason(wx.current, wx.hourly);
  const verdict =
    sprayStateWords(rating, wx.current.isDay === false).phrase +
    (reason ? `: ${reason.phrase}` : '');

  return (
    <button
      type="button"
      className="wx-chip"
      onClick={() => router.push('/weather')}
      aria-label={`Weather: ${Math.round(wx.current.temp)}°, ${wx.current.description}, ${verdict}`}
    >
      <div className="wx-ico">
        <CloudSun className="size-4 text-water" />
      </div>
      <div>
        <div className="wx-temp">
          {Math.round(wx.current.temp)}°
          <span className="font-normal text-ink-3"> {Math.round(wx.current.windSpeed)} mph</span>
        </div>
        <div className="wx-loc">
          {wx.current.description} · {verdict}
        </div>
      </div>
    </button>
  );
}

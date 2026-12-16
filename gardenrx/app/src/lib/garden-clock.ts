import { LOCATION } from '@/config/thresholds';

/**
 * The garden's own clock. Open-Meteo's stamps ("2026-12-15T14:00") are on the
 * garden's clock with no offset, so a moment is compared with one by writing
 * the moment on that clock too, never by parsing the stamp with `new Date`:
 * that reads it on whatever clock the code runs on (the add-on's server may
 * be UTC, a browser may be anywhere).
 */

/** "YYYY-MM-DDTHH:MM" for `at` on the garden's own clock (the forecast's clock). */
export function gardenStamp(at: Date): string {
  const p = Object.fromEntries(
    new Intl.DateTimeFormat('en-CA', {
      timeZone: LOCATION.timezone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    })
      .formatToParts(at)
      .map((x) => [x.type, x.value])
  );
  return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`;
}

/** The moment a "YYYY-MM-DDTHH:MM" on the garden's clock names. */
export function gardenMoment(stamp: string): Date {
  const wall = Date.parse(`${stamp.slice(0, 16)}:00Z`);
  // The garden's offset from UTC at that moment, read twice so a stamp next
  // to a clock change settles on the right side of it.
  let at = wall;
  for (let i = 0; i < 2; i++) at = wall - (Date.parse(`${gardenStamp(new Date(at))}:00Z`) - at);
  return new Date(at);
}

/**
 * A calendar day ("YYYY-MM-DD", or a value starting with one) in words, the
 * same day on the server and in any browser. A date-only value parsed with
 * `new Date` is UTC midnight, and formatting that on a US clock shows the day
 * before; this formats the day itself.
 */
export function formatDay(day: string, options: Intl.DateTimeFormatOptions): string {
  return new Date(`${day.slice(0, 10)}T12:00:00Z`).toLocaleDateString('en-US', {
    ...options,
    timeZone: 'UTC',
  });
}

import type { Harvest } from '@/lib/database.types';
import { localDate } from '@/lib/ha/summary';
import { pickTotal } from '@/lib/pick-amount';

/**
 * The most recent day anything was picked, described once. Every pick logged
 * on that day (on the garden's clock) is in it, so two picks of one crop on
 * the same day read as their sum, "Tomatoes, 1.7 lb (2 picks)", never as
 * whichever was logged last; several crops are listed, most picked first.
 */
export type LastPickDay = {
  /** The newest pick's time. */
  at: string;
  /** One sentence for the whole day, without the date. */
  summary: string;
};

export function lastPickDay<T extends Pick<Harvest, 'id' | 'harvested_at' | 'weight' | 'unit'>>(
  harvests: T[],
  cropName: (h: T) => string | undefined,
  timeZone: string
): LastPickDay | null {
  const dayOf = (h: { harvested_at: string }) => {
    const t = Date.parse(h.harvested_at);
    return Number.isFinite(t) ? localDate(new Date(t), timeZone) : h.harvested_at.slice(0, 10);
  };
  // Newest first by the moment each pick was logged, not by its text: a
  // stamp written with an offset sorts by when it happened.
  const at = (h: { harvested_at: string }) => {
    const t = Date.parse(h.harvested_at);
    return Number.isFinite(t) ? t : -Infinity;
  };
  const sorted = [...harvests].sort((a, b) => at(b) - at(a) || b.id - a.id);
  const newest = sorted[0];
  if (!newest) return null;
  const day = dayOf(newest);
  const byCrop = new Map<string, Array<{ weight: number; unit: string }>>();
  for (const h of sorted) {
    if (dayOf(h) !== day) continue;
    const name = cropName(h) ?? 'Unknown crop';
    byCrop.set(name, [...(byCrop.get(name) ?? []), { weight: Number(h.weight), unit: h.unit }]);
  }
  const summary = [...byCrop]
    .sort((a, b) => b[1].length - a[1].length)
    .map(
      ([name, picks]) =>
        `${name}, ${pickTotal(picks)}${picks.length > 1 ? ` (${picks.length} picks)` : ''}`
    )
    .join('; ');
  return { at: newest.harvested_at, summary };
}

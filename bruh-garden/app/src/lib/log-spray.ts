/**
 * What logging a spray does, in one place for the planner, History and the
 * Home Assistant services: the record itself, the stock it used, and the
 * queued sprays it carried out.
 */

import type { DbClient } from '@/lib/db/query';
import type { Product } from '@/lib/database.types';
import { parseSize } from '@/lib/container';
import { calculateDose } from '@/lib/dose';
import { gardenStamp } from '@/lib/garden-clock';
import { deductionFor } from '@/lib/inventory-deduct';

export type SprayLine = { product_id: number; rate_applied: number | null; rate_unit: string };

/**
 * The event, then its products and crops, and the event taken back if any of
 * those could not be saved: a spray logged without its products is worse than
 * none.
 */
export async function recordSpray(
  db: DbClient,
  spray: {
    date: string;
    notes: string | null;
    gallons: number | null;
    lines: SprayLine[];
    cropIds: number[];
  }
): Promise<{ id: number; created_at: string } | { error: string }> {
  const { data: event, error } = await db
    .from('spray_events')
    .insert({ date: spray.date, notes: spray.notes, volume_gallons: spray.gallons })
    .select()
    .single();
  if (error || !event)
    return { error: `The spray was not logged: ${error?.message ?? 'no row came back'}.` };
  const writes = await Promise.all([
    ...spray.lines.map((p) =>
      db.from('spray_event_products').insert({
        spray_event_id: event.id,
        product_id: p.product_id,
        rate_applied: p.rate_applied,
        rate_unit: p.rate_unit,
      })
    ),
    ...spray.cropIds.map((crop_id) =>
      db.from('spray_event_crops').insert({ spray_event_id: event.id, crop_id })
    ),
  ]);
  if (writes.some((w) => w.error)) {
    await db.from('spray_events').delete().eq('id', event.id);
    return { error: 'The spray was not logged: its products or crops could not be saved.' };
  }
  return { id: event.id, created_at: event.created_at };
}

/**
 * When a stock row's level was last set, as written by a deduction for a spray
 * logged at `loggedAt` (the event's `created_at`): never before that spray.
 * Your stock calls a product's level not updated when a spray that used it was
 * logged after this time (`levelNotUpdated`), and the browser's clock that
 * writes `now` from the planner can run behind the server's that wrote
 * `created_at`.
 */
export function stampAfter(now: Date, loggedAt: string | undefined): string {
  const at = loggedAt ? Date.parse(loggedAt) : NaN;
  return new Date(Number.isFinite(at) ? Math.max(now.getTime(), at) : now.getTime()).toISOString();
}

/**
 * Is this product's level already not updated since a spray (`levelNotUpdated`)?
 * `before`: count only sprays logged before this time.
 */
export async function levelUnsure(
  db: DbClient,
  stock: Array<{ id: number; product_id: number; updated_at: string }>,
  before?: string
): Promise<boolean> {
  if (!stock.length) return false;
  const { data: used } = await db
    .from('spray_event_products')
    .select('*')
    .eq('product_id', stock[0].product_id);
  if (!used?.length) return false;
  const { data: events } = await db
    .from('spray_events')
    .select('*')
    .in(
      'id',
      used.map((u) => u.spray_event_id)
    );
  const end = before ? Date.parse(before) : Infinity;
  const earlier = (events ?? []).filter((e) => Date.parse(e.created_at) < end);
  return levelNotUpdated(stock, earlier, used).size > 0;
}

/** Start a stock row for a product: one full container of the size it is sold
 *  in. Answers what went wrong, or null. */
export async function startStock(
  db: DbClient,
  product: Pick<Product, 'id' | 'price_size' | 'price_dollars'>
): Promise<string | null> {
  const { size, unit } = parseSize(product.price_size);
  const { error } = await db.from('treatment_inventory').insert({
    product_id: product.id,
    quantity: size ?? 0,
    unit,
    bottle_size: size,
    bottle_unit: unit,
    bottles: 1,
    cost_dollars: product.price_dollars,
  });
  return error?.message ?? null;
}

/**
 * Take what the spray used out of stock. Best-effort: the spray is logged
 * whether or not the stock could be adjusted. `loggedAt`: the spray event's
 * `created_at`. A level an earlier spray left unsure stays so: this spray's
 * amount says nothing of that one's.
 */
export async function deductStock(
  db: DbClient,
  lines: SprayLine[],
  gallons: number,
  now: Date,
  loggedAt?: string
): Promise<string[]> {
  const deducted: string[] = [];
  for (const p of lines) {
    if (p.rate_applied == null) continue;
    const { data: inv } = await db
      .from('treatment_inventory')
      .select('*')
      .eq('product_id', p.product_id)
      .order('id');
    const item = inv?.[0];
    if (!item) continue;
    const used = deductionFor(calculateDose(p.rate_applied, p.rate_unit, gallons), item.unit);
    if (used === null) continue;
    const unsure = loggedAt ? await levelUnsure(db, inv, loggedAt) : false;
    const { error } = await db
      .from('treatment_inventory')
      .update({
        quantity: Math.max(0, (item.quantity ?? 0) - used),
        ...(unsure ? {} : { updated_at: stampAfter(now, loggedAt) }),
      })
      .eq('id', item.id);
    if (!error) deducted.push(`${Math.round(used * 100) / 100} ${item.unit}`);
  }
  return deducted;
}

/**
 * Clear the queued sprays this one carried out: every crop and every product of
 * the queued spray was in it. One that shares only a crop is still to be done,
 * of two plans for the same mix on the same crops only the earlier is done, and
 * a plan made after the day of the spray is not that spray.
 */
export async function clearQueuedBy(
  db: DbClient,
  day: string,
  cropIds: number[],
  productIds: number[]
): Promise<number[]> {
  const [{ data: queued }, { data: qCrops }, { data: qProducts }] = await Promise.all([
    db.from('queued_sprays').select('*').order('id'),
    db.from('queued_spray_crops').select('*'),
    db.from('queued_spray_products').select('*'),
  ]);
  const cleared: number[] = [];
  const done = new Set<string>();
  const byDay = [...(queued ?? [])].sort((a, b) =>
    (a.planned_date ?? '').localeCompare(b.planned_date ?? '')
  );
  for (const q of byDay) {
    if (gardenStamp(new Date(q.created_at)).slice(0, 10) > day) continue;
    const crops = (qCrops ?? []).filter((c) => c.queued_spray_id === q.id).map((c) => c.crop_id);
    const products = (qProducts ?? [])
      .filter((p) => p.queued_spray_id === q.id)
      .map((p) => p.product_id);
    if (!crops.length || !crops.every((id) => cropIds.includes(id))) continue;
    if (!products.every((id) => productIds.includes(id))) continue;
    const mix = `${crops.sort((a, b) => a - b)}|${products.sort((a, b) => a - b)}`;
    if (done.has(mix)) continue;
    done.add(mix);
    const { error } = await db.from('queued_sprays').delete().eq('id', q.id);
    if (!error) cleared.push(q.id);
  }
  return cleared;
}

/**
 * Swap a spray's products or crops for new ones. The new rows are in before the
 * old go, so a connection dropped half way never leaves the spray without any.
 */
export async function replaceRows(
  db: DbClient,
  table: 'spray_event_products' | 'spray_event_crops' | 'queued_spray_products',
  parent: { spray_event_id: number } | { queued_spray_id: number },
  rows: object[]
): Promise<boolean> {
  const t = table as 'spray_event_products';
  const of = parent as { spray_event_id: number };
  const { data: old, error: readError } = await db.from(t).select('id').match(of);
  if (readError || !old) return false;
  const { data: added, error: addError } = await db
    .from(t)
    .insert(rows.map((r) => ({ ...of, ...r })) as never)
    .select('id');
  if (addError || !added) return false;
  if (!old.length) return true;
  const { error: dropError } = await db
    .from(t)
    .delete()
    .in(
      'id',
      old.map((r) => r.id)
    );
  if (!dropError) return true;
  await db
    .from(t)
    .delete()
    .in(
      'id',
      added.map((r) => r.id)
    );
  return false;
}

/**
 * A level set this long or less before a spray was logged is taken as that
 * spray's own deduction. Before 0.3.3 a deduction was stamped with a clock
 * read before the spray was saved (milliseconds early on the server, and on
 * the browser's own clock from the planner, which can sit a little behind
 * the server's), so a row deducted for its spray could read as set before it.
 * What this can hide: a level set by hand within ten minutes before a spray
 * logged with no amount. Then the level is minutes old and was set by the
 * person about to spray, which is as near to right as the note could make it.
 */
const SAME_LOGGING_MS = 10 * 60 * 1000;

/** A spray a stock row's level does not account for: its day (YYYY-MM-DD)
 *  and when it was logged (the event's `created_at`). */
export type UsedSince = { day: string; at: string };

/** "Aug 19" for a YYYY-MM-DD day (a calendar day, so no clock shift). */
export const usedDay = (date: string) =>
  new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' }).format(
    new Date(`${date}T12:00:00Z`)
  );

/**
 * For each product in stock, the last logged spray that used it and that its
 * level was not set after: no amount could be taken off (no rate, a count,
 * "from stock" left off) or the spray came in some other way. A level is set
 * after a spray when the row's `updated_at` (which a deduction, the level bar
 * and every other setting of the amount move; an edit of its price, size,
 * count or unit does not) is later than when the spray was
 * logged, less `SAME_LOGGING_MS`, or falls on a later day than the spray's
 * own: a spray logged today for August is accounted for by a bottle
 * restocked in September. A product kept in more than one row is judged by
 * the one set last, and the note goes on its first row, the one a deduction
 * takes from (`deductStock`).
 */
export function levelNotUpdated(
  stock: Array<{ id: number; product_id: number; updated_at: string }>,
  events: Array<{ id: number; date: string; created_at: string }>,
  eventProducts: Array<{ spray_event_id: number; product_id: number }>
): Map<number, UsedSince> {
  const byId = new Map(events.map((e) => [e.id, e]));
  const rows = new Map<number, { id: number; set: number }>();
  for (const r of stock) {
    const set = Date.parse(r.updated_at);
    if (!Number.isFinite(set)) continue;
    const seen = rows.get(r.product_id);
    rows.set(r.product_id, {
      id: seen ? Math.min(seen.id, r.id) : r.id,
      set: seen ? Math.max(seen.set, set) : set,
    });
  }
  const out = new Map<number, UsedSince>();
  const last = new Map<number, number>();
  for (const ep of eventProducts) {
    const row = rows.get(ep.product_id);
    const e = byId.get(ep.spray_event_id);
    const at = e ? Date.parse(e.created_at) : NaN;
    if (!row || !e || !Number.isFinite(at)) continue;
    const day = e.date.slice(0, 10);
    const setDay = gardenStamp(new Date(row.set)).slice(0, 10);
    if (at - row.set <= SAME_LOGGING_MS || setDay > day) continue;
    if ((last.get(row.id) ?? -Infinity) >= at) continue;
    last.set(row.id, at);
    out.set(row.id, { day, at: e.created_at });
  }
  return out;
}

/** A product this year's sprays used that Your stock does not list. */
export type UsedNotStocked = {
  productId: number;
  /** The last spray that used it: its day (YYYY-MM-DD) and its id, to correct it. */
  day: string;
  eventId: number;
  /** How many of this year's sprays used it. */
  sprays: number;
};

/** The products used in the sprays of `today`'s year, up to today, with no row
 *  in Your stock, the last used first. A row with none left is still a row. */
export function usedNotStocked(
  stock: Array<{ product_id: number }>,
  events: Array<{ id: number; date: string }>,
  eventProducts: Array<{ spray_event_id: number; product_id: number }>,
  today: string
): UsedNotStocked[] {
  const stocked = new Set(stock.map((r) => r.product_id));
  const byId = new Map(events.map((e) => [e.id, e]));
  const used = new Map<number, Map<number, string>>();
  for (const ep of eventProducts) {
    const day = byId.get(ep.spray_event_id)?.date.slice(0, 10);
    if (!day || stocked.has(ep.product_id) || day > today) continue;
    if (day.slice(0, 4) !== today.slice(0, 4)) continue;
    const of = used.get(ep.product_id) ?? new Map<number, string>();
    of.set(ep.spray_event_id, day);
    used.set(ep.product_id, of);
  }
  return [...used]
    .map(([productId, of]) => {
      const [eventId, day] = [...of].sort((a, b) => b[1].localeCompare(a[1]) || b[0] - a[0])[0];
      return { productId, day, eventId, sprays: of.size };
    })
    .sort((a, b) => b.day.localeCompare(a.day) || a.productId - b.productId);
}

/**
 * What logging a spray does, in one place for the planner, History and the
 * Home Assistant services: the record itself, the stock it used, and the
 * queued sprays it carried out.
 */

import type { DbClient } from '@/lib/db/query';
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
): Promise<{ id: number } | { error: string }> {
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
  return { id: event.id };
}

/**
 * Take what the spray used out of stock. Best-effort: the spray is logged
 * whether or not the stock could be adjusted.
 */
export async function deductStock(
  db: DbClient,
  lines: SprayLine[],
  gallons: number,
  now: Date
): Promise<string[]> {
  const deducted: string[] = [];
  for (const p of lines) {
    if (p.rate_applied == null) continue;
    const { data: inv } = await db
      .from('treatment_inventory')
      .select('*')
      .eq('product_id', p.product_id);
    const item = inv?.[0];
    if (!item) continue;
    const used = deductionFor(calculateDose(p.rate_applied, p.rate_unit, gallons), item.unit);
    if (used === null) continue;
    const { error } = await db
      .from('treatment_inventory')
      .update({ quantity: Math.max(0, (item.quantity ?? 0) - used), updated_at: now.toISOString() })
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

'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { createClient } from '@/lib/db/client';
import { gardenStamp } from '@/lib/garden-clock';
import { clearQueuedBy, deductStock, replaceRows, type SprayLine } from '@/lib/log-spray';
import { useToast } from '@/components/ui/toast';
import type { MixPlan } from '@/lib/mix-planner';

/** Minimal shape needed to remove — and later restore — a queued spray. */
export interface RemovableQueuedSpray {
  id: number;
  planned_date: string | null;
  notes: string | null;
  products: Array<{ product_id: number; rate_applied: number | null; rate_unit?: string | null }>;
  crops: Array<{ crop_id: number }>;
}

export function useSprayMutations(
  sprayerGallons: number,
  /** Asks about products not in stock (`useStockQuestion`); null: cancelled. */
  ask: <L extends { product_id: number }>(lines: L[]) => Promise<L[] | null>
) {
  const router = useRouter();
  const { toast } = useToast();
  const [logging, setLogging] = useState<string | null>(null);

  async function queueSpray(
    plan: MixPlan,
    rates: Record<string, number>,
    notes: Record<string, string>
  ) {
    setLogging(plan.id);
    const supabase = createClient();

    const { data: queued, error: queueErr } = await supabase
      .from('queued_sprays')
      .insert({ notes: notes[plan.id] || null })
      .select()
      .single();

    if (queueErr || !queued) {
      console.error('Queue spray failed:', queueErr);
      toast({
        variant: 'error',
        title: "Couldn't queue spray",
        description: 'Nothing was saved — check your connection and try again.',
      });
      setLogging(null);
      return null;
    }

    const results = await Promise.all([
      ...plan.products.map((p) =>
        supabase.from('queued_spray_products').insert({
          queued_spray_id: queued.id,
          product_id: p.product.id,
          rate_applied: rates[`${plan.id}-${p.product.id}`] ?? p.suggestedRate,
          rate_unit: p.rateUnit,
        })
      ),
      ...plan.crops.map((c) =>
        supabase.from('queued_spray_crops').insert({
          queued_spray_id: queued.id,
          crop_id: c.id,
        })
      ),
    ]);

    if (results.some((r) => r.error)) {
      console.error(
        'Queue spray detail insert failed:',
        results.map((r) => r.error).filter(Boolean)
      );
      await rollbackQueued(queued.id);
      toast({
        variant: 'error',
        title: "Couldn't queue spray",
        description: "The spray wasn't saved — please try again.",
      });
      setLogging(null);
      return null;
    }

    setLogging(null);
    toast({
      variant: 'success',
      title: 'Spray queued',
      description: `${plan.crops.map((c) => c.name).join(', ')} · ${plan.products.map((p) => p.product.brand).join(' + ')}`,
    });
    router.refresh();
    return queued.id;
  }

  async function rollbackQueued(id: number) {
    const supabase = createClient();
    try {
      await supabase.from('queued_spray_products').delete().eq('queued_spray_id', id);
      await supabase.from('queued_spray_crops').delete().eq('queued_spray_id', id);
      await supabase.from('queued_sprays').delete().eq('id', id);
    } catch (e) {
      console.error('Rollback of queued spray failed:', e);
    }
  }

  async function rollbackEvent(id: number) {
    const supabase = createClient();
    try {
      await supabase.from('spray_event_products').delete().eq('spray_event_id', id);
      await supabase.from('spray_event_crops').delete().eq('spray_event_id', id);
      await supabase.from('spray_events').delete().eq('id', id);
    } catch (e) {
      console.error('Rollback of spray event failed:', e);
    }
  }

  /** Insert a spray event + its product/crop rows atomically (rolls back on partial failure). */
  async function insertSprayEvent(
    notes: string | null,
    volumeGallons: number | null,
    products: Array<{ product_id: number; rate_applied: number | null; rate_unit?: string }>,
    cropIds: number[]
  ): Promise<{ ok: boolean; eventId?: number; createdAt?: string }> {
    const supabase = createClient();
    const { data: event, error: eventErr } = await supabase
      .from('spray_events')
      .insert({ notes: notes || null, volume_gallons: volumeGallons })
      .select()
      .single();

    if (eventErr || !event) {
      console.error('Spray event insert failed:', eventErr);
      return { ok: false };
    }

    const results = await Promise.all([
      ...products.map((p) =>
        supabase.from('spray_event_products').insert({
          spray_event_id: event.id,
          product_id: p.product_id,
          rate_applied: p.rate_applied,
          ...(p.rate_unit ? { rate_unit: p.rate_unit } : {}),
        })
      ),
      ...cropIds.map((cropId) =>
        supabase.from('spray_event_crops').insert({ spray_event_id: event.id, crop_id: cropId })
      ),
    ]);

    if (results.some((r) => r.error)) {
      console.error(
        'Spray event detail insert failed:',
        results.map((r) => r.error).filter(Boolean)
      );
      await rollbackEvent(event.id);
      return { ok: false };
    }

    return { ok: true, eventId: event.id, createdAt: event.created_at };
  }

  async function logMix(
    plan: MixPlan,
    rates: Record<string, number>,
    notes: Record<string, string>,
    volumeGallons?: number
  ) {
    const products = await ask(
      plan.products.map((p) => ({
        product_id: p.product.id,
        rate_applied: rates[`${plan.id}-${p.product.id}`] ?? p.suggestedRate,
        rate_unit: p.rateUnit,
      }))
    );
    if (!products) return false;
    setLogging(plan.id);
    const cropIds = plan.crops.map((c) => c.id);
    const gallons = volumeGallons ?? sprayerGallons;

    const { ok, createdAt } = await insertSprayEvent(
      notes[plan.id] || null,
      gallons,
      products,
      cropIds
    );

    if (!ok) {
      toast({
        variant: 'error',
        title: "Couldn't log spray",
        description: 'Nothing was saved — check your connection and try again.',
      });
      setLogging(null);
      return false;
    }

    const supabase = createClient();
    const now = new Date();
    await clearQueuedBy(
      supabase,
      gardenStamp(now).slice(0, 10),
      cropIds,
      plan.products.map((p) => p.product.id)
    );
    await deductStock(supabase, products, gallons, now, createdAt);

    setLogging(null);
    toast({
      variant: 'success',
      title: 'Spray logged',
      description: `${plan.crops.map((c) => c.name).join(', ')} · coverage updated.`,
    });
    router.refresh();
    return true;
  }

  /** Answers whether the changes were saved. */
  async function saveQueuedEdit(id: number, lines: SprayLine[], editNotes: string) {
    setLogging(`edit-${id}`);
    const supabase = createClient();
    const saved =
      (await replaceRows(supabase, 'queued_spray_products', { queued_spray_id: id }, lines)) &&
      !(
        await supabase
          .from('queued_sprays')
          .update({ notes: editNotes || null })
          .eq('id', id)
      ).error;
    setLogging(null);
    toast(
      saved
        ? { variant: 'success', title: 'Spray updated' }
        : {
            variant: 'error',
            title: "Couldn't save changes",
            description: 'Check your connection and try again.',
          }
    );
    router.refresh();
    return saved;
  }

  async function removeQueuedSpray(spray: RemovableQueuedSpray) {
    setLogging(`remove-${spray.id}`);
    const supabase = createClient();
    const { error } = await supabase.from('queued_sprays').delete().eq('id', spray.id);
    setLogging(null);

    if (error) {
      console.error('Remove queued spray failed:', error);
      toast({ variant: 'error', title: "Couldn't remove spray", description: 'Please try again.' });
      return;
    }

    toast({
      variant: 'info',
      title: 'Queued spray removed',
      action: { label: 'Undo', onClick: () => restoreQueuedSpray(spray) },
    });
    router.refresh();
  }

  async function restoreQueuedSpray(spray: RemovableQueuedSpray) {
    const supabase = createClient();
    const { data: queued, error } = await supabase
      .from('queued_sprays')
      .insert({ planned_date: spray.planned_date, notes: spray.notes })
      .select()
      .single();

    const failed = (e: unknown) => {
      console.error('Restore queued spray failed:', e);
      toast({
        variant: 'error',
        title: "Couldn't restore spray",
        description: 'Please re-create it.',
      });
    };
    if (error || !queued) return failed(error);

    const results = await Promise.all([
      ...spray.products.map((p) =>
        supabase.from('queued_spray_products').insert({
          queued_spray_id: queued.id,
          product_id: p.product_id,
          rate_applied: p.rate_applied,
          ...(p.rate_unit ? { rate_unit: p.rate_unit } : {}),
        })
      ),
      ...spray.crops.map((c) =>
        supabase
          .from('queued_spray_crops')
          .insert({ queued_spray_id: queued.id, crop_id: c.crop_id })
      ),
    ]);
    const lost = results.find((r) => r.error);
    if (lost) {
      await rollbackQueued(queued.id);
      return failed(lost.error);
    }

    toast({ variant: 'success', title: 'Spray restored' });
    router.refresh();
  }

  async function logQueuedSpray(qs: {
    id: number;
    notes: string | null;
    products: Array<{ product_id: number; rate_applied: number | null; rate_unit?: string | null }>;
    crops: Array<{ crop_id: number }>;
  }) {
    const products = await ask(
      qs.products.map((p) => ({
        product_id: p.product_id,
        rate_applied: p.rate_applied,
        rate_unit: p.rate_unit ?? undefined,
      }))
    );
    if (!products) return;
    setLogging(`queued-${qs.id}`);
    const cropIds = qs.crops.map((c) => c.crop_id);

    const { ok, createdAt } = await insertSprayEvent(qs.notes, sprayerGallons, products, cropIds);

    if (!ok) {
      toast({
        variant: 'error',
        title: "Couldn't log spray",
        description: 'Nothing was saved — the queued spray is unchanged. Try again.',
      });
      setLogging(null);
      return;
    }

    const supabase = createClient();
    const { error: delErr } = await supabase.from('queued_sprays').delete().eq('id', qs.id);
    if (delErr) console.error('Clearing queued spray after log failed:', delErr);

    await deductStock(
      supabase,
      products.map((p) => ({ ...p, rate_unit: p.rate_unit ?? 'fl oz/gal' })),
      sprayerGallons,
      new Date(),
      createdAt
    );

    setLogging(null);
    toast({ variant: 'success', title: 'Spray logged', description: 'Coverage updated.' });
    router.refresh();
  }

  return {
    logging,
    queueSpray,
    logMix,
    saveQueuedEdit,
    removeQueuedSpray,
    restoreQueuedSpray,
    logQueuedSpray,
  };
}

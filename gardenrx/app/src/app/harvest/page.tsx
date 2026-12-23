import { createClient } from '@/lib/db/server';
import {
  fetchVarieties,
  fetchCrops,
  fetchCropGroups,
  fetchSprayHistory,
  fetchInventory,
  fetchProducts,
  fetchCropUses,
  fetchVarietyStages,
} from '@/lib/queries';
import { sprayEventCost } from '@/lib/spray-cost';
import { SPRAYER } from '@/config/thresholds';
import { HarvestTracker } from '@/components/harvest-tracker';
import { HarvestCalendar } from '@/components/harvest-calendar';
import { HarvestStatusCards, type StatusCrop } from '@/components/harvest-status-cards';
import { computeCropPhi, isPicked, unknownCropPhi } from '@/lib/phi';
import { gardenIsSouth, harvestSeason } from '@/lib/harvest-windows';
import { gardenStamp } from '@/lib/garden-clock';
import { applyPhenology } from '@/lib/phenology';
import { needsCoverageNow, cropStages, groupStages } from '@/lib/coverage-season';
import { PageShell } from '@/components/ui/page-shell';

export const dynamic = 'force-dynamic';

export default async function HarvestPage() {
  const supabase = await createClient();

  const [
    varieties,
    crops,
    cropGroups,
    { data: harvests },
    sprayHistory,
    inventory,
    products,
    cropUses,
    varietyStages,
  ] = await Promise.all([
    fetchVarieties(),
    fetchCrops(),
    fetchCropGroups(),
    supabase.from('harvests').select('*').order('harvested_at', { ascending: false }),
    fetchSprayHistory(),
    fetchInventory(),
    fetchProducts(),
    fetchCropUses(),
    fetchVarietyStages(),
  ]);

  // Season spray cost — only the products actually applied in THIS season's spray
  // events (not all-time, and not the full purchase price of what's in inventory).
  const now = new Date();
  const seasonYear = gardenStamp(now).slice(0, 4);
  const invByProduct = new Map(inventory.map((i) => [i.product_id, i] as const));
  const sprayCost = sprayHistory.sprayEvents
    .filter((ev) => ev.date.startsWith(seasonYear))
    .reduce((sum, ev) => {
      const eps = sprayHistory.sprayEventProducts.filter((ep) => ep.spray_event_id === ev.id);
      return sum + sprayEventCost(eps, invByProduct, ev.volume_gallons ?? SPRAYER.gallons).cost;
    }, 0);

  // Pre-harvest interval (PHI): for each crop, the sprays whose product carries a
  // PHI for that crop's group — used to warn when a pick is logged too soon after.
  const cropById = new Map(crops.map((c) => [c.id, c] as const));
  const productById = new Map(products.map((p) => [p.id, p] as const));
  const phiByProductGroup = new Map<string, number>();
  for (const cu of cropUses)
    if (cu.phi_days != null)
      phiByProductGroup.set(`${cu.product_id}:${cu.crop_group_id}`, cu.phi_days);
  const phiSprays: Record<number, { date: string; phiDays: number; brand: string }[]> = {};
  for (const ev of sprayHistory.sprayEvents) {
    const evProducts = sprayHistory.sprayEventProducts.filter((ep) => ep.spray_event_id === ev.id);
    for (const ec of sprayHistory.sprayEventCrops.filter((x) => x.spray_event_id === ev.id)) {
      const crop = cropById.get(ec.crop_id);
      if (!crop?.crop_group_id) continue;
      for (const ep of evProducts) {
        const phi = phiByProductGroup.get(`${ep.product_id}:${crop.crop_group_id}`);
        if (phi != null && phi > 0) {
          (phiSprays[ec.crop_id] ??= []).push({
            date: ev.date,
            phiDays: phi,
            brand: productById.get(ep.product_id)?.brand ?? 'a spray',
          });
        }
      }
    }
  }

  // ── Harvest status cards (Do not harvest / Ready / Developing) ──
  const cropGroupName = new Map(cropGroups.map((g) => [g.id, g.name] as const));
  // Stages follow the date, so a crop that is dormant or past harvest is not
  // "ready" — unless the picks log says it is still being picked (a fall crop
  // outlasting its group's calendar): a pick in the last two weeks wins.
  const effectiveStages = applyPhenology(varietyStages, varieties, crops, cropGroups, now);
  const RECENT_PICK_MS = 14 * 86400000;
  const pickedRecently = new Set(
    (harvests ?? [])
      .filter((h) => now.getTime() - Date.parse(h.harvested_at) < RECENT_PICK_MS)
      .map((h) => h.crop_id)
  );
  // Resting (every variety dormant or past harvest) by the stages Crops shows.
  const groupStage = groupStages(cropGroups, now);
  const restingByStage = (cropId: number) => {
    const group = cropById.get(cropId)?.crop_group_id ?? null;
    const stages = cropStages(cropId, varieties, effectiveStages, groupStage(group));
    return !needsCoverageNow(stages.map((stage) => ({ stage })));
  };
  const fmtShort = (d: Date | null) =>
    d ? d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' }) : '';

  const brandOf = (id: number) => productById.get(id)?.brand ?? 'a spray';
  const doNotHarvest: StatusCrop[] = [];
  const ready: StatusCrop[] = [];
  const developing: StatusCrop[] = [];
  let offSeason = 0;
  for (const crop of crops) {
    const group = crop.crop_group_id ? (cropGroupName.get(crop.crop_group_id) ?? null) : null;
    const phi = computeCropPhi(
      crop.id,
      crop.crop_group_id,
      sprayHistory.sprayEvents,
      sprayHistory.sprayEventProducts,
      sprayHistory.sprayEventCrops,
      phiByProductGroup,
      brandOf,
      now
    );
    const w = harvestSeason(crop.id, varieties, now);
    // Whatever the season: a window can be unknown, or early this year.
    if (phi.active && isPicked(group)) {
      doNotHarvest.push({
        id: crop.id,
        name: crop.name,
        group,
        note: `Safe ${fmtShort(phi.endDate)} · ${phi.daysLeft}d left`,
      });
      continue;
    }
    // A resting crop is neither ready nor developing: it is off season, and is
    // counted once in the line under the cards instead. Off season is the
    // Crops screen's own rule (every variety dormant or past harvest), whether
    // or not the crop has a known harvest window, so the two screens count the
    // same crops; the one exception is a crop still being picked while its
    // window is open, which stays ready.
    if (restingByStage(crop.id) && !(pickedRecently.has(crop.id) && w.inSeason)) {
      offSeason++;
      continue;
    }
    if (w.inSeason) {
      const unknown = unknownCropPhi(
        crop.id,
        crop.crop_group_id,
        sprayHistory.sprayEvents,
        sprayHistory.sprayEventProducts,
        sprayHistory.sprayEventCrops,
        cropUses,
        brandOf,
        now
      );
      const label = unknown ? ` · check the ${unknown.product} label before picking` : '';
      ready.push({
        id: crop.id,
        name: crop.name,
        group,
        note: `${w.phrase ?? 'In season'}${label}`,
      });
    } else if (w.phrase)
      // Its window is still to open this year.
      developing.push({ id: crop.id, name: crop.name, group, note: w.phrase });
  }

  return (
    <PageShell title="Harvest" meta="Track your yield">
      <HarvestStatusCards
        doNotHarvest={doNotHarvest}
        ready={ready}
        developing={developing}
        offSeason={offSeason}
      />
      <HarvestTracker
        harvests={harvests ?? []}
        varieties={varieties}
        crops={crops}
        cropGroups={cropGroups}
        seasonYear={seasonYear}
        sprayCost={sprayCost}
        phiSprays={phiSprays}
      />

      {/* Expected harvest windows — reference, kept at the bottom */}
      <HarvestCalendar
        crops={crops}
        varieties={varieties}
        cropGroups={cropGroups}
        south={gardenIsSouth()}
      />
    </PageShell>
  );
}

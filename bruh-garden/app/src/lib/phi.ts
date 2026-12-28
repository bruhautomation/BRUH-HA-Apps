/**
 * Pre-harvest interval (PHI) status for a crop, computed from logged sprays +
 * the product↔crop-group PHI in `crop_uses`. This is the same rule the Harvest
 * tracker uses (spray date + phi_days), evaluated against "now" so Today / Crops
 * can show "do not harvest" without reimplementing the math.
 */

import type { SprayEvent, SprayEventProduct, SprayEventCrop, CropUse } from '@/lib/database.types';
import { gardenStamp } from '@/lib/garden-clock';

export interface CropPhi {
  /** The crop has at least one PHI-bearing spray on record. */
  applies: boolean;
  /** Currently within a pre-harvest interval (do not harvest). */
  active: boolean;
  /** Days until the longest-running PHI clears (0 when not active). */
  daysLeft: number;
  /** Date the PHI clears. */
  endDate: Date | null;
  /** Brand driving the longest-running PHI. */
  product: string | null;
  /** Date the driving spray was applied. */
  appliedDate: Date | null;
}

const NONE: CropPhi = {
  applies: false,
  active: false,
  daysLeft: 0,
  endDate: null,
  product: null,
  appliedDate: null,
};

export function buildPhiByProductGroup(cropUses: CropUse[]): Map<string, number> {
  const m = new Map<string, number>();
  for (const cu of cropUses) {
    if (cu.phi_days != null && cu.phi_days > 0) {
      m.set(`${cu.product_id}:${cu.crop_group_id}`, cu.phi_days);
    }
  }
  return m;
}

/** Groups nothing is picked from: a pre-harvest interval says nothing there. */
const NOT_PICKED = new Set(['Ornamentals', 'Turf Grass', 'Orchard Floor', 'Structures & Premise']);

/** Whether a crop of this group is grown to be picked. A crop with no group is. */
export function isPicked(groupName: string | null | undefined): boolean {
  return !NOT_PICKED.has(groupName ?? '');
}

const dayMs = (iso: string) => Date.parse(iso.slice(0, 10) + 'T12:00:00Z');

export function computeCropPhi(
  cropId: number,
  cropGroupId: number | null,
  sprayEvents: SprayEvent[],
  sprayEventProducts: SprayEventProduct[],
  sprayEventCrops: SprayEventCrop[],
  phiByProductGroup: Map<string, number>,
  productBrand: (id: number) => string,
  now: Date,
  today: string = gardenStamp(now).slice(0, 10)
): CropPhi {
  if (cropGroupId == null) return NONE;
  // Today is the garden's date, not UTC's: on a US evening UTC is already
  // tomorrow, and an interval read against it would end a day early.
  const todayMs = dayMs(today);
  const eventIds = new Set(
    sprayEventCrops.filter((ec) => ec.crop_id === cropId).map((ec) => ec.spray_event_id)
  );
  if (eventIds.size === 0) return NONE;

  let sawPhi = false;
  let worst: CropPhi = NONE;
  for (const ev of sprayEvents) {
    if (!eventIds.has(ev.id)) continue;
    const sDay = dayMs(ev.date);
    if (isNaN(sDay) || sDay > todayMs) continue;
    for (const ep of sprayEventProducts) {
      if (ep.spray_event_id !== ev.id) continue;
      const phi = phiByProductGroup.get(`${ep.product_id}:${cropGroupId}`);
      if (phi == null || phi <= 0) continue;
      sawPhi = true;
      const elapsed = Math.round((todayMs - sDay) / 86400000);
      if (elapsed < phi) {
        const daysLeft = phi - elapsed;
        if (!worst.active || daysLeft > worst.daysLeft) {
          worst = {
            applies: true,
            active: true,
            daysLeft,
            endDate: new Date(sDay + phi * 86400000),
            product: productBrand(ep.product_id),
            appliedDate: new Date(sDay),
          };
        }
      }
    }
  }
  if (worst.active) return worst;
  return { ...NONE, applies: sawPhi };
}

/** A spray whose pre-harvest interval is not on file for the crop. */
export interface UnknownPhi {
  product: string;
  appliedDate: Date;
}

/**
 * The newest spray on a crop whose pre-harvest interval the app does not know:
 * the crop has no group, the product has no label entry for its group, or the
 * entry carries no figure. Such a crop is never "clear"; only the label can
 * say. A spray older than the longest interval on file is over whatever its
 * label says, so it is let go.
 */
export function unknownCropPhi(
  cropId: number,
  cropGroupId: number | null,
  sprayEvents: SprayEvent[],
  sprayEventProducts: SprayEventProduct[],
  sprayEventCrops: SprayEventCrop[],
  cropUses: CropUse[],
  productBrand: (id: number) => string,
  now: Date
): UnknownPhi | null {
  const todayMs = dayMs(gardenStamp(now));
  const longest = cropUses.reduce((m, cu) => Math.max(m, cu.phi_days ?? 0), 0);
  const known = new Set(
    cropUses
      .filter((cu) => cu.crop_group_id === cropGroupId && cu.phi_days != null)
      .map((cu) => cu.product_id)
  );
  const eventIds = new Set(
    sprayEventCrops.filter((ec) => ec.crop_id === cropId).map((ec) => ec.spray_event_id)
  );
  let newest: UnknownPhi | null = null;
  for (const ev of sprayEvents) {
    const sDay = dayMs(ev.date);
    if (!eventIds.has(ev.id) || isNaN(sDay) || sDay > todayMs) continue;
    if ((todayMs - sDay) / 86400000 >= longest) continue;
    if (newest && newest.appliedDate.getTime() >= sDay) continue;
    const ep = sprayEventProducts.find(
      (p) => p.spray_event_id === ev.id && !known.has(p.product_id)
    );
    if (ep) newest = { product: productBrand(ep.product_id), appliedDate: new Date(sDay) };
  }
  return newest;
}

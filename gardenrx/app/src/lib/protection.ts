import type {
  Product,
  SprayEvent,
  SprayEventProduct,
  SprayEventCrop,
  ActiveIngredient,
  IngredientType,
} from './database.types';
import { COVERAGE_DEFAULTS } from '@/config/thresholds';
import { formatDay, gardenMoment, gardenStamp } from '@/lib/garden-clock';

// Coverage status for a crop + coverage type
export type CoverageStatus = 'green' | 'yellow' | 'red';

export interface CoverageInfo {
  status: CoverageStatus;
  product: Product;
  coverageType: IngredientType;
  dateApplied: Date;
  daysRemaining: number;
  rainSinceSpray: number; // inches
  rainFastDeadline: Date;
  wasRainedOnBeforeRainFast: boolean;
  label: string; // Human-readable summary
}

interface SprayRecord {
  event: SprayEvent;
  product: Product;
  ingredients: ActiveIngredient[];
  rateApplied: number | null;
}

/**
 * Get all spray records for a specific crop, sorted most recent first.
 */
export function getSprayRecordsForCrop(
  cropId: number,
  sprayEvents: SprayEvent[],
  eventProducts: SprayEventProduct[],
  eventCrops: SprayEventCrop[],
  products: Product[],
  productIngredientMap: Map<number, ActiveIngredient[]>
): SprayRecord[] {
  // Find events that include this crop
  const cropEventIds = new Set(
    eventCrops.filter((ec) => ec.crop_id === cropId).map((ec) => ec.spray_event_id)
  );

  // Index products by id so the inner loop is a O(1) lookup rather than a
  // linear scan of the ~250-row catalog per applied product.
  const productById = new Map(products.map((p) => [p.id, p] as const));

  const records: SprayRecord[] = [];

  for (const event of sprayEvents) {
    if (!cropEventIds.has(event.id)) continue;

    const prods = eventProducts.filter((ep) => ep.spray_event_id === event.id);
    for (const ep of prods) {
      const product = productById.get(ep.product_id);
      if (!product) continue;

      records.push({
        event,
        product,
        ingredients: productIngredientMap.get(product.id) || [],
        rateApplied: ep.rate_applied,
      });
    }
  }

  // Sort most recent first
  records.sort((a, b) => new Date(b.event.date).getTime() - new Date(a.event.date).getTime());
  return records;
}

/**
 * Get the primary coverage type for a product based on its active ingredients.
 * A product is classified by the type of its first ingredient.
 */
export function getProductCoverageType(ingredients: ActiveIngredient[]): IngredientType | null {
  if (ingredients.length === 0) return null;
  // Prefer fungicide > insecticide > bactericide > herbicide
  const priority: IngredientType[] = ['fungicide', 'insecticide', 'bactericide', 'herbicide'];
  for (const type of priority) {
    if (ingredients.some((i) => i.type === type)) return type;
  }
  return ingredients[0].type;
}

/**
 * Compute coverage status for a crop + coverage type.
 * Uses the most recent spray of that type.
 */
export function computeCoverage(
  sprayRecords: SprayRecord[],
  coverageType: IngredientType,
  now: Date,
  precipHistory: Array<{ time: string; precipitation: number }>
): CoverageInfo | null {
  // Find the most recent spray record matching this coverage type
  const record = sprayRecords.find((r) => {
    const type = getProductCoverageType(r.ingredients);
    return type === coverageType;
  });

  if (!record) return null;

  const dateApplied = new Date(record.event.date);
  const product = record.product;
  const intervalDays = product.cover_spray_interval_days || COVERAGE_DEFAULTS.intervalDays;
  const rainFastnessHours = product.rain_fastness_hours || COVERAGE_DEFAULTS.rainFastnessHours;
  const rainTolerance = product.rain_tolerance_inches || COVERAGE_DEFAULTS.rainToleranceInches;

  const expiryDate = new Date(dateApplied);
  expiryDate.setDate(expiryDate.getDate() + intervalDays);

  // Rain is weighed from when the spray went on, not from the date's midnight
  // in UTC (the garden's evening before, in the US).
  const sprayedAt = sprayMoment(record.event);
  const rainFastDeadline = new Date(sprayedAt.getTime() + rainFastnessHours * 3600000);

  const cumulativeRainInches = cumulativeRainSince(sprayedAt, precipHistory);
  const rainDuringRainFast = cumulativeRainSince(sprayedAt, precipHistory, rainFastDeadline);

  const msRemaining = expiryDate.getTime() - now.getTime();
  const daysRemaining = Math.max(0, Math.ceil(msRemaining / (1000 * 60 * 60 * 24)));

  // Determine status
  let status: CoverageStatus;

  if (daysRemaining <= 0) {
    status = 'red';
  } else if (cumulativeRainInches >= rainTolerance * 2) {
    // Rain washed — coverage gone regardless of time
    status = 'red';
  } else if (daysRemaining <= 4 || cumulativeRainInches >= rainTolerance) {
    status = 'yellow';
  } else {
    status = 'green';
  }

  // Rain fell within the rain-fast window, so the spray was vulnerable before bonding.
  const wasRainedOnBeforeRainFast = rainDuringRainFast > 0;

  // Build label. The date is the spray's calendar day, the same day wherever
  // this runs (formatting its UTC midnight showed the day before in the US).
  const applied = formatDay(record.event.date, { month: 'short', day: 'numeric' });
  let label: string;
  if (status === 'red' && daysRemaining <= 0) {
    label = `${product.brand} applied ${applied} — coverage expired`;
  } else if (status === 'red') {
    label = `${product.brand} applied ${applied} — rain-washed (${cumulativeRainInches.toFixed(1)}" since spray)`;
  } else {
    label = `${product.brand} applied ${applied} — ${daysRemaining} day${daysRemaining !== 1 ? 's' : ''} remaining`;
    if (cumulativeRainInches > 0) {
      label += ` (${cumulativeRainInches.toFixed(1)}" rain since spray)`;
    }
  }

  return {
    status,
    product,
    coverageType,
    dateApplied,
    daysRemaining,
    rainSinceSpray: cumulativeRainInches,
    rainFastDeadline,
    wasRainedOnBeforeRainFast,
    label,
  };
}

/**
 * When a spray went on. A spray has a date on the garden's calendar; when it
 * was logged that same day, the moment it was logged is when it went on (a
 * spray logged at 9 pm went on after the afternoon's shower, not before it).
 * Logged on another day, only the date is known, and the start of that day on
 * the garden's clock stands for it: the evening before is not counted, and
 * none of the day's own rain is missed (a 9 am shower on a spray put on at 7 am
 * still counts).
 */
export function sprayMoment(event: Pick<SprayEvent, 'date' | 'created_at'>): Date {
  const day = event.date.slice(0, 10);
  const logged = event.created_at ? new Date(event.created_at) : null;
  if (logged && !Number.isNaN(logged.getTime()) && gardenStamp(logged).slice(0, 10) === day) {
    return logged;
  }
  return gardenMoment(`${day}T00:00`);
}

/**
 * The hours of precipitation history that fell after `since` and, with
 * `until`, by `until`. Each stamp is on the garden's clock with no offset and
 * ends the hour its amount fell in, so the moments are written on the garden's
 * clock and compared with the stamps as they are: an hour counts when it ended
 * after `since` and by `until`. Parsing a stamp with `new Date` would read it
 * on the clock of whatever runs this (UTC on the add-on's server).
 */
export function rainHoursBetween(
  since: Date,
  precipHistory: Array<{ time: string; precipitation: number }>,
  until?: Date
): Array<{ time: string; precipitation: number }> {
  const from = gardenStamp(since);
  const to = until ? gardenStamp(until) : null;
  return precipHistory.filter((h) => {
    const t = h.time.slice(0, 16);
    return t > from && (to === null || t <= to);
  });
}

/** Inches of rain after `since` (and by `until`), from the hourly precipitation history. */
export function cumulativeRainSince(
  since: Date,
  precipHistory: Array<{ time: string; precipitation: number }>,
  until?: Date
): number {
  return rainHoursBetween(since, precipHistory, until).reduce((sum, h) => sum + h.precipitation, 0);
}

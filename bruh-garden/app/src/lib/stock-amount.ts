/**
 * How a stock amount is shown anywhere it is listed: in the household's units,
 * the US ones BRUH Garden keeps everywhere else (pounds and ounces for picks, °F,
 * mph, a sprayer tank in gallons), and to one decimal unless the row's
 * percentage needs more: 0.75 of 1 lb reads "0.75", not "0.8" (which would
 * say 80% beside a bar at 75%). A bottle
 * tracked in millilitres or a bag tracked in grams is converted for display
 * (the stored row is unchanged), so a liquid always reads in fluid ounces (or
 * gallons for a jug of a gallon or more) and a dry product in ounces (or
 * pounds from a pound up). A count stays a count. The amount and the size it
 * is "of" share one unit, chosen from the size, so a row never mixes two, and
 * the row says how many containers the size covers, so "of 4 gal" across four
 * bottles cannot be read as four gallons a bottle.
 *
 * One function, so the Stock page and the Home Assistant card cannot word the
 * same bottle differently.
 */

/** US fluid ounces per unit, for the volume units a product can be tracked in. */
const FL_OZ_PER: Record<string, number> = {
  'fl oz': 1,
  mL: 1 / 29.5735,
  tsp: 1 / 6,
  tbsp: 0.5,
  pt: 16,
  qt: 32,
  gal: 128,
};
/** Ounces (weight) per unit. */
const OZ_PER: Record<string, number> = { oz: 1, lb: 16, g: 1 / 28.3495 };

import { containerNoun, formForUnit, parseSize } from '@/lib/container';

/**
 * "% left" at or below this is low stock: the one line the Stock page's level
 * bar turns red at, the stock sensor counts and the Home Assistant card names.
 * Above it a row is simply in stock; there is no second, in-between band.
 */
export const LOW_STOCK_PCT = 20;

/** Whether a stock row is low: none left, or a known level at or below LOW_STOCK_PCT. */
export function isLowStock(quantity: number, pct: number | null): boolean {
  return (Number(quantity) || 0) <= 0 || (pct != null && pct <= LOW_STOCK_PCT);
}

/** At most `digits` decimals (one by default), no trailing zeros; a sliver above zero is "<0.1". */
export function stockNumber(n: number, digits = 1): string {
  const v = Number(n) || 0;
  const f = 10 ** digits;
  const r = Math.round(v * f) / f;
  if (r === 0 && v > 0) return `<${1 / f}`;
  return r.toLocaleString('en-US', { maximumFractionDigits: digits });
}

/**
 * The amount left, to the fewest decimals (one to three) at which it gives the
 * same whole percentage of the size shown beside it as the level bar does.
 */
function amountAgreeing(amount: number, size: number): string {
  const shownSize = Number(stockNumber(size).replace(/,/g, '')) || size;
  const pct = Math.round((amount / size) * 100);
  for (let d = 1; d < 3; d++) {
    const f = 10 ** d;
    if (Math.round((Math.round(amount * f) / f / shownSize) * 100) === pct) {
      return stockNumber(amount, d);
    }
  }
  return stockNumber(amount, 3);
}

/**
 * The unit a stock row is shown in and the factor from the stored unit to it.
 * `size` (in the stored unit) is what picks the larger unit: the bottle or bag,
 * or the amount itself when no size is known.
 */
function displayUnit(unit: string, size: number): { unit: string; factor: number } {
  const fl = FL_OZ_PER[unit];
  if (fl != null) {
    return size * fl >= 128 ? { unit: 'gal', factor: fl / 128 } : { unit: 'fl oz', factor: fl };
  }
  const oz = OZ_PER[unit];
  if (oz != null) {
    return size * oz >= 16 ? { unit: 'lb', factor: oz / 16 } : { unit: 'oz', factor: oz };
  }
  return { unit, factor: 1 };
}

/**
 * "0.75 lb left of 1 lb in 1 bag", "3.2 gal left of 4 gal in 4 bottles" (the
 * size is all the containers together), or "13.5 fl oz" when the size is not
 * known.
 */
export function stockAmount(
  quantity: number,
  unit: string,
  capacity: number | null,
  containers: number | null = 1
): string {
  const q = Number(quantity) || 0;
  const cap = capacity != null && capacity > 0 ? capacity : null;
  const d = displayUnit(unit, cap ?? q);
  if (cap == null) return `${stockNumber(q * d.factor)} ${d.unit}`;
  const n = containers != null && containers > 0 ? containers : 1;
  const noun = containerNoun(formForUnit(unit), n);
  return `${amountAgreeing(q * d.factor, cap * d.factor)} ${d.unit} left of ${stockNumber(cap * d.factor)} ${d.unit} in ${n} ${noun}`;
}

/**
 * A product's pack size as printed on the bottle: a US size keeps its own
 * unit ("16 oz", "4 lb"), and a size saved in millilitres or grams after a
 * unit change ("472.88 mL") is converted the way its stock row is, so it reads
 * "16 fl oz" in the Catalog and Your stock alike. Words after the size ("concentrate")
 * are kept; a label with no size in it is shown as written.
 */
export function packSize(priceSize: string | null | undefined): string | null {
  const label = priceSize?.trim();
  if (!label) return null;
  const { size, unit } = parseSize(label);
  if (size == null || !(size > 0)) return label;
  // A US size is shown in its own unit, as printed ("16 oz" stays 16 oz, not
  // "1 lb"); only a metric one is converted to the unit Your stock uses.
  const d = unit === 'mL' || unit === 'g' ? displayUnit(unit, size) : { unit, factor: 1 };
  const shown = `${stockNumber(size * d.factor)} ${d.unit}`;
  const rest = label.replace(/^.*?\d[\d.]*\s*(?:fl\s*oz|gallons?|gal|lbs?|oz|ml|g)\b/i, '').trim();
  return rest ? `${shown} ${rest}` : shown;
}

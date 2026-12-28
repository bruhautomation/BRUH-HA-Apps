/**
 * Physical form of a treatment, inferred from the unit it's measured in, so the
 * Stock page can talk about the right kind of container and offer sensible units.
 *
 *   liquid → concentrate/RTU in a BOTTLE, measured by volume (fl oz, mL, gal…)
 *   dry    → wettable powder / soluble powder / WDG granule in a BAG or jar,
 *            measured by WEIGHT (lb, oz, g)
 *   count  → pre-measured PACKS / tablets, measured by count
 *
 * Pure module (no React) so both server and client components can use it.
 */

export type ProductForm = 'liquid' | 'dry' | 'count';

/** Volume units (liquids). NOTE: "oz" is treated as WEIGHT — use "fl oz" for fluid. */
export const VOLUME_UNITS = ['mL', 'fl oz', 'tbsp', 'tsp', 'pt', 'qt', 'gal'] as const;
/** Weight units (dry goods — powders, granules, bags). */
export const WEIGHT_UNITS = ['g', 'oz', 'lb'] as const;
/** Count units (packets, tablets). */
export const COUNT_UNITS = ['ct', 'packets'] as const;

/** All units offered in the picker, grouped by form (drives <optgroup>s). */
export const UNIT_GROUPS: { label: string; form: ProductForm; units: readonly string[] }[] = [
  { label: 'Liquid · volume', form: 'liquid', units: VOLUME_UNITS },
  { label: 'Dry · weight', form: 'dry', units: WEIGHT_UNITS },
  { label: 'Count', form: 'count', units: COUNT_UNITS },
];

export function formForUnit(unit: string | null | undefined): ProductForm {
  if (unit && (WEIGHT_UNITS as readonly string[]).includes(unit)) return 'dry';
  if (unit && (COUNT_UNITS as readonly string[]).includes(unit)) return 'count';
  return 'liquid';
}

const CONTAINER: Record<ProductForm, { one: string; many: string }> = {
  liquid: { one: 'bottle', many: 'bottles' },
  dry: { one: 'bag', many: 'bags' },
  count: { one: 'pack', many: 'packs' },
};

/** The container noun for a form, singular by default or plural when count ≠ 1. */
export function containerNoun(form: ProductForm, count = 1): string {
  return Math.abs(count) === 1 ? CONTAINER[form].one : CONTAINER[form].many;
}

// Longer tokens first + word boundary so "gallon" isn't matched as "g" (grams).
const SIZE_RE = /(\d{1,7}(?:\.\d{1,4})?)\s{0,3}(fl\s{0,3}oz|gallon|gal|lb|oz|ml|g)\b/i;

function sizeMatch(priceSize: string): RegExpMatchArray | null {
  // A label is a few words; anything longer is not one, and capping it (and
  // the digit runs below) keeps a crafted value from making the match slow,
  // now that a Home Assistant service can hand this a string.
  return priceSize.slice(0, 120).match(SIZE_RE);
}

/**
 * Parse a price_size label like "32 oz concentrate" into a numeric size + our unit.
 * Shared by the Stock page and the Home Assistant service that starts
 * stocking a product, so the two open the same bottle.
 */
export function parseSize(priceSize: string | null): { size: number | null; unit: string } {
  if (!priceSize) return { size: null, unit: 'fl oz' };
  priceSize = priceSize.slice(0, 120);
  const m = sizeMatch(priceSize);
  if (!m) return { size: null, unit: 'fl oz' };
  const size = parseFloat(m[1]);
  const raw = m[2].toLowerCase().replace(/\s+/g, ' ');
  const liquid = /concentrate|fl\s{0,3}oz|gal|ml/i.test(priceSize);
  const unit =
    raw === 'ml'
      ? 'mL'
      : raw === 'gallon' || raw === 'gal'
        ? 'gal'
        : raw === 'lb'
          ? 'lb'
          : raw === 'g'
            ? 'g'
            : raw === 'fl oz'
              ? 'fl oz'
              : raw === 'oz'
                ? liquid
                  ? 'fl oz'
                  : 'oz'
                : 'fl oz';
  return { size, unit };
}

/**
 * Whether a size label's own unit is a volume ("16 fl oz", "140 mL",
 * "1 gallon"), so the product it sizes is a liquid. A bare "oz" is not one:
 * it is read as weight, which is why a liquid's size says "fl oz".
 */
export function sizeIsVolume(priceSize: string | null): boolean {
  const m = priceSize ? sizeMatch(priceSize) : null;
  return !!m && /^(fl\s*oz|gallon|gal|ml)$/i.test(m[2]);
}

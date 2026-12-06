/**
 * How a stock amount is shown anywhere it is listed: in the household's units,
 * the US ones GardenRX keeps everywhere else (pounds and ounces for picks, °F,
 * mph, a sprayer tank in gallons), and to at most one decimal. A bottle
 * tracked in millilitres or a bag tracked in grams is converted for display
 * (the stored row is unchanged), so a liquid always reads in fluid ounces (or
 * gallons for a jug of a gallon or more) and a dry product in ounces (or
 * pounds from a pound up). A count stays a count. The amount and the size it
 * is "of" share one unit, chosen from the size, so a row never mixes two.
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

/** At most one decimal, no trailing ".0"; a sliver above zero is "<0.1". */
export function stockNumber(n: number): string {
  const v = Number(n) || 0;
  const r = Math.round(v * 10) / 10;
  if (r === 0 && v > 0) return '<0.1';
  return r.toLocaleString('en-US', { maximumFractionDigits: 1 });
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

/** "13.5 of 16 fl oz", or "13.5 fl oz" when the size is not known. */
export function stockAmount(quantity: number, unit: string, capacity: number | null): string {
  const q = Number(quantity) || 0;
  const cap = capacity != null && capacity > 0 ? capacity : null;
  const d = displayUnit(unit, cap ?? q);
  return cap != null
    ? `${stockNumber(q * d.factor)} of ${stockNumber(cap * d.factor)} ${d.unit}`
    : `${stockNumber(q * d.factor)} ${d.unit}`;
}

/**
 * How a pick's amount is shown anywhere it is listed: in the household's unit,
 * pounds and ounces, the same as the season total and the per-crop figures. A
 * pick logged in grams or kilograms is converted for display (the stored row
 * is unchanged), and a count stays a count. One function, so the panel's picks
 * log, Today's last pick and the Lovelace card cannot word it differently.
 */
const LB_PER: Record<string, number> = { lb: 1, oz: 1 / 16, kg: 2.20462, g: 1 / 453.592 };

const trim = (n: number, places: number) => String(Math.round(n * 10 ** places) / 10 ** places);

export function pickAmount(weight: number, unit: string): string {
  const w = Number(weight) || 0;
  const per = LB_PER[unit];
  if (per == null) return `${trim(w, 3)} ${unit}`;
  const lb = w * per;
  return lb >= 0.995 || lb === 0 ? `${trim(lb, 2)} lb` : `${trim(lb * 16, 1)} oz`;
}

/**
 * Several picks' amounts as one, worded as `pickAmount` words one: weights
 * summed in pounds, anything counted summed in its own unit ("1.7 lb",
 * "12 ct", "1.7 lb and 12 ct").
 */
export function pickTotal(picks: Array<{ weight: number; unit: string }>): string {
  let lb = 0;
  let weighed = false;
  const other = new Map<string, number>();
  for (const p of picks) {
    const w = Number(p.weight) || 0;
    const per = LB_PER[p.unit];
    if (per != null) {
      lb += w * per;
      weighed = true;
    } else {
      other.set(p.unit, (other.get(p.unit) ?? 0) + w);
    }
  }
  const parts = weighed ? [pickAmount(lb, 'lb')] : [];
  for (const [unit, n] of other) parts.push(pickAmount(n, unit));
  return parts.join(' and ');
}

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

import type { ActiveIngredient } from '@/lib/database.types';

/** One resistance group a product belongs to: "IRAC 3A", "FRAC 11". */
export type ResistanceGroup = {
  /** The committee whose list the number is from. A number alone is not a
   *  group: IRAC 5 (spinosad) and FRAC 5 have nothing in common. */
  scheme: string;
  group: string;
  /** "IRAC 3A". */
  label: string;
  /** How the ingredient that is in this group works, when the catalog says. */
  modeOfAction: string | null;
};

/** Bactericides (streptomycin, FRAC 25) are on the FRAC list too. */
const SCHEME: Record<string, string> = {
  fungicide: 'FRAC',
  bactericide: 'FRAC',
  insecticide: 'IRAC',
  herbicide: 'HRAC',
};

type Counted = Pick<ActiveIngredient, 'name'>;

/** How many active ingredients a product has. The catalog holds some mixes as
 *  one record ("Rimsulfuron + Metsulfuron-methyl"), which is two; a plus inside
 *  a name ("GA4+7") is part of it. */
export function activeCount(ingredients: ReadonlyArray<Counted>): number {
  return ingredients.reduce((n, i) => n + i.name.split(' + ').length, 0);
}

/** A combination product has two or more active ingredients, of whatever kinds.
 *  The Catalog's filter and heading and the product's icon all ask this. */
export function isCombination(ingredients: ReadonlyArray<Counted>): boolean {
  return activeCount(ingredients) > 1;
}

type Grouped = Pick<ActiveIngredient, 'type' | 'frac_irac_hrac_group'> & {
  mode_of_action?: string | null;
};

/**
 * Every resistance group in a product, each once, in its ingredients' order.
 * The catalog holds some pairs as one ingredient ("Pyraclostrobin + Boscalid",
 * "11 + 7"), which are two groups. Every screen and rule that reads a group
 * reads this, so none of them stops at the first ingredient.
 */
export function resistanceGroups(ingredients: ReadonlyArray<Grouped>): ResistanceGroup[] {
  const out = new Map<string, ResistanceGroup>();
  for (const i of ingredients) {
    // A record that mixes kinds names the list where it changes ("3A + FRAC 7 +
    // 11"): what comes before a FRAC number there is an insecticide's.
    const parts = (i.frac_irac_hrac_group ?? '').split('+').map((p) => p.trim());
    let scheme = parts.some((p) => p.startsWith('FRAC ')) ? 'IRAC' : (SCHEME[i.type] ?? 'Group');
    for (const part of parts) {
      const named = /^(FRAC|IRAC|HRAC) (.+)$/.exec(part);
      if (named) scheme = named[1];
      const group = named ? named[2] : part;
      const label = `${scheme} ${group}`;
      if (!group || out.has(label)) continue;
      out.set(label, { scheme, group, label, modeOfAction: i.mode_of_action ?? null });
    }
  }
  return [...out.values()];
}

/** "IRAC 3A + FRAC 11 + FRAC 7", or null when no ingredient has a group. */
export function groupsText(ingredients: ReadonlyArray<Grouped>): string | null {
  return (
    resistanceGroups(ingredients)
      .map((g) => g.label)
      .join(' + ') || null
  );
}

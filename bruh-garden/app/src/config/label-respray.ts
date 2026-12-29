/**
 * How often a label says to spray again, for the catalog's products whose
 * `cover_spray_interval_days` is empty because the label gives a range, a limit
 * or a different number for each crop, which one number of days cannot hold.
 *
 * Pesticide safety data: an entry is only ever written from the label itself,
 * read on the EPA's site (Pesticide Product Label System) or a copy of the
 * container's label, and names it. A product with no entry and no number says
 * "check the label", which is all the app then knows. `null` is a label that
 * was read and gives no number of days.
 *
 * These are words for a person to read. Due dates do not use them.
 */
export type LabelRespray = {
  /** After "Re-spray": "every 7 to 14 days". */
  text: string;
  /** What the short form leaves out. */
  note?: string;
};

export const LABEL_RESPRAY: Record<number, LabelRespray | null> = {
  // GardenTech Daconil Fungicide Concentrate: EPA Reg. No. 67572-82 (label of 2024-07-15).
  18: {
    text: 'every 5 to 14 days, by crop',
    note: 'Fruit trees are sprayed by growth stage, and some conifers every 3 to 4 weeks.',
  },
  // Bonide Eight, permethrin 2.5%: EPA Reg. No. 4-408 (container label, revised 9/25).
  83: {
    text: 'every 4 to 10 days, by crop',
    note: 'On fruit trees the label gives no number of days: repeat as needed, up to its season limit. On lawns, 2 weeks.',
  },
  // Bonide Thuricide BT: EPA Reg. No. 4-226 (label of 2016-04-29).
  101: { text: 'every 7 days, as needed', note: 'Spray again after heavy rain.' },
  // Bonide Citrus, Fruit & Nut Orchard Spray: EPA Reg. No. 67702-17-4 (container label).
  152: { text: 'every 7 to 10 days, or after rain' },
  // Quali-Pro Negate 37WG: EPA Reg. No. 53883-307 (label of 2024-10-30).
  195: { text: 'after 4 to 6 weeks, if needed', note: 'Never more than once every 4 weeks.' },
  // 3-in-1 Insect, Disease & Mite Control: EPA Reg. No. 92564-31 (label of 2025-01-27).
  234: { text: 'every 7 to 14 days, as needed' },
  // Suspend SC: EPA Reg. No. 432-763 (label of 2017-04-21).
  235: { text: 'every 21 days, as needed' },
  // NyGuard IGR Concentrate: EPA Reg. No. 1021-1603 (label of 2023-06-21).
  236: {
    text: 'every 2 to 4 weeks, as needed',
    note: 'Outdoors the label says every 28 or 30 days, by pest.',
  },
  // Neem oil 70%: EPA Reg. No. 70051-2 (label of 2026-11-20).
  237: { text: 'every 7 to 14 days', note: 'Up to 21 days apart for mites.' },
  // Ortho MAX Garden Disease Control: EPA Reg. No. 239-2522 (label of 2017-09-13).
  239: {
    text: 'every 5 to 14 days, by crop',
    note: 'Fruit trees are sprayed by growth stage, and some conifers every 21 days.',
  },
  // BioAdvanced Fruit, Citrus & Vegetable: EPA Reg. No. 92564-46 (label of 2019-03-20).
  240: { text: 'once a year at most' },
  // Bonide Fruit Tree Spray (captan, malathion, carbaryl): EPA Reg. No. 4-122 (label of 2012-10-02).
  242: {
    text: 'at least 7 to 14 days apart, by crop',
    note: 'Apples, cherries and strawberries 7 days, peaches 11, grapes 14.',
  },
  // Compare-N-Save 41% glyphosate: EPA Reg. No. 84009-27 (container label): "may
  // require a repeat application if they regrow", with no number of days.
  250: null,
  // ferti-lome Fire Blight Spray: EPA Reg. No. 7401-311 (label of 2010-09-07).
  255: { text: 'every 3 to 4 days in bloom, then 5 to 7' },
  // Bonide Malathion 50%: EPA Reg. No. 4-99 (container label).
  256: {
    text: 'at least 10 days apart',
    note: 'Twice a year at most. Peaches 11 days apart, citrus 30.',
  },
};

/**
 * What the catalog says of a product's re-spray interval: the days on file, the
 * label's own words, or that there is nothing here to go by. `known` is false
 * only for the last two sentences, which are not a figure.
 */
export function resprayText(product: { id: number; cover_spray_interval_days: number | null }): {
  text: string;
  note: string | null;
  known: boolean;
} {
  const days = product.cover_spray_interval_days;
  if (days != null) return { text: `Re-spray ${days}d`, note: null, known: true };
  const label = LABEL_RESPRAY[product.id];
  if (label) return { text: `Re-spray ${label.text}`, note: label.note ?? null, known: true };
  return {
    text: label === null ? 'Re-spray interval not on label' : 'Re-spray: check the label',
    note: null,
    known: false,
  };
}

import type {
  ActiveIngredient,
  Crop,
  Product,
  SprayEvent,
  SprayEventCrop,
  SprayEventProduct,
  PhenologicalStage,
} from '@/lib/database.types';
import { computeCoverage, getSprayRecordsForCrop } from '@/lib/protection';
import { needsCoverageNow, sprayMissing } from '@/lib/coverage-season';
import { stageIndex, stageLabel } from '@/lib/stage-color';
import { isAnnualCrop } from '@/lib/crop-catalog';

/** Where a crop is in its season, as every spray screen words it. */
export type SeasonState = 'needs' | 'covered' | 'growing' | 'dormant' | 'finished';

export const SEASON_LABEL: Record<SeasonState, string> = {
  needs: 'Needs cover',
  covered: 'Covered',
  growing: 'Growing',
  dormant: 'Dormant',
  finished: 'Finished',
};

/** The furthest-along stage of a crop's varieties, or null with none. */
export function topStage(stages: PhenologicalStage[]): PhenologicalStage | null {
  return stages.length ? stages.reduce((a, b) => (stageIndex(b) > stageIndex(a) ? b : a)) : null;
}

/**
 * The word a crop's status is shown with: its furthest-along stage
 * ("Dormant", "Fruit Set"), or "Finished for the year" for an annual at rest
 * (nothing comes back). The Crops list and the Tank crop picker both call
 * this, so one crop cannot be "Finished for the year" on one and "Dormant" on
 * the other. `stages` are the crop's variety stages (`cropStages`).
 */
export function cropStatusWord(input: {
  name: string;
  groupName: string | null;
  stages: PhenologicalStage[];
}): string | null {
  const top = topStage(input.stages);
  if (top == null) return null;
  if (finishedForYear(input)) return 'Finished for the year';
  return stageLabel(top);
}

/**
 * An annual at rest: nothing of it comes back, so it is finished for the
 * year rather than dormant. The Crops list's word (`cropStatusWord`) and
 * Today's off-season lines both ask this.
 */
export function finishedForYear(input: {
  name: string;
  groupName: string | null;
  stages: PhenologicalStage[];
}): boolean {
  if (input.stages.length === 0) return false;
  const resting = !needsCoverageNow(input.stages.map((stage) => ({ stage })));
  return resting && isAnnualCrop(input.name, input.groupName);
}

/**
 * The season state of one crop, by the rule Today uses to ask for a spray
 * (`sprayMissing`): Needs cover, or Covered/Growing while it is in season, or
 * Dormant/Finished while it rests. `stages` are the crop's variety stages
 * (`cropStages`). Today, the Weather spray chips and the Tank crop list all
 * read this, so a crop cannot be due on one and resting on another.
 */
export function cropSeasonState(input: {
  crop: Crop;
  stages: PhenologicalStage[];
  sprayEvents: SprayEvent[];
  sprayEventProducts: SprayEventProduct[];
  sprayEventCrops: SprayEventCrop[];
  products: Product[];
  ingredientMap: Map<number, ActiveIngredient[]>;
  precipHistory: Array<{ time: string; precipitation: number }>;
  now: Date;
}): SeasonState {
  const { crop, stages, now } = input;
  const active = needsCoverageNow(stages.map((stage) => ({ stage })));
  if (!active)
    return stages.length > 0 && stages.every((s) => s === 'post_harvest') ? 'finished' : 'dormant';
  const monitored = crop.track_fungicide || crop.track_insecticide;
  if (!monitored) return 'growing';
  const records = getSprayRecordsForCrop(
    crop.id,
    input.sprayEvents,
    input.sprayEventProducts,
    input.sprayEventCrops,
    input.products,
    input.ingredientMap
  );
  const missing = sprayMissing({
    active,
    inBloom: stages.includes('bloom'),
    monitorFung: crop.track_fungicide,
    monitorIns: crop.track_insecticide,
    fung: crop.track_fungicide
      ? computeCoverage(records, 'fungicide', now, input.precipHistory)
      : null,
    ins: crop.track_insecticide
      ? computeCoverage(records, 'insecticide', now, input.precipHistory)
      : null,
  });
  return missing.length > 0 ? 'needs' : 'covered';
}

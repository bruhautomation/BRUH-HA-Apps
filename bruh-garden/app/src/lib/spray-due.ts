import {
  fetchCrops,
  fetchCropGroups,
  fetchVarieties,
  fetchVarietyStages,
  fetchProducts,
  fetchProductIngredients,
  fetchActiveIngredients,
  fetchSprayHistory,
  buildIngredientMap,
} from '@/lib/queries';
import { applyPhenology } from '@/lib/phenology';
import { cropStages, groupStages } from '@/lib/coverage-season';
import { cropSeasonState } from '@/lib/crop-season-state';

/**
 * Whether any active crop needs a spray now, by the rule Today uses (see
 * `sprayMissing`). For screens that show spray windows without Today's own
 * per-crop table, so they never offer a spray Today would not ask for.
 */
export async function anySprayDue(
  precipHistory: Array<{ time: string; precipitation: number }>,
  now: Date = new Date()
): Promise<boolean> {
  const [crops, cropGroups, varieties, varietyStages, products, pis, ais, history] =
    await Promise.all([
      fetchCrops({ activeOnly: true }),
      fetchCropGroups(),
      fetchVarieties(),
      fetchVarietyStages(),
      fetchProducts(),
      fetchProductIngredients(),
      fetchActiveIngredients(),
      fetchSprayHistory(),
    ]);
  const ingredientMap = buildIngredientMap(pis, ais);
  const effective = applyPhenology(varietyStages, varieties, crops, cropGroups, now);
  const groupStage = groupStages(cropGroups, now);
  return crops.some(
    (crop) =>
      cropSeasonState({
        crop,
        stages: cropStages(crop.id, varieties, effective, groupStage(crop.crop_group_id)),
        sprayEvents: history.sprayEvents,
        sprayEventProducts: history.sprayEventProducts,
        sprayEventCrops: history.sprayEventCrops,
        products,
        ingredientMap,
        precipHistory,
        now,
      }) === 'needs'
  );
}

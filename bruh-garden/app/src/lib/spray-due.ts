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
import { nextSprayJob, restingCrops } from '@/lib/off-season';
import { sprayWait, type WeatherData } from '@/lib/weather';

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

/**
 * What the top bar's pill says in place of "good to spray" (`sprayWait`): null
 * when a spray is due, when none is coming, or when now suits the next one. The
 * job is the one Today's headline and the Weather page name.
 */
export async function nextSprayWait(
  weather: WeatherData,
  now: Date = new Date()
): Promise<ReturnType<typeof sprayWait>> {
  if (await anySprayDue(weather.precipHistory, now)) return null;
  const [crops, cropGroups, varieties, varietyStages] = await Promise.all([
    fetchCrops({ activeOnly: true }),
    fetchCropGroups(),
    fetchVarieties(),
    fetchVarietyStages(),
  ]);
  const effective = applyPhenology(varietyStages, varieties, crops, cropGroups, now);
  const groupStage = groupStages(cropGroups, now);
  const job = nextSprayJob(
    restingCrops(
      crops.map((crop) => ({
        crop,
        stages: cropStages(crop.id, varieties, effective, groupStage(crop.crop_group_id)).map(
          (stage) => ({ stage })
        ),
      })),
      cropGroups
    ),
    now
  );
  return job ? sprayWait(weather, job.on, now) : null;
}

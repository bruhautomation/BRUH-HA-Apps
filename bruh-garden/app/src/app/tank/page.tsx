import {
  fetchCrops,
  fetchVarieties,
  fetchVarietyStages,
  fetchProducts,
  fetchProductIngredients,
  fetchActiveIngredients,
  fetchCropGroups,
  fetchCropUses,
  fetchTankMixRules,
  fetchSprayHistory,
  fetchQueuedSprays,
  fetchInventory,
  buildIngredientRecord,
  buildIngredientMap,
} from '@/lib/queries';
import {
  fetchWeather,
  findBestSprayWindows,
  getCurrentSprayRating,
  suitableDayText,
} from '@/lib/weather';
import { cropStages, groupStages } from '@/lib/coverage-season';
import { cropSeasonState, cropStatusWord, type SeasonState } from '@/lib/crop-season-state';
import { applyPhenology } from '@/lib/phenology';
import { restingCrops, sprayJobs } from '@/lib/off-season';
import type { PhenologicalStage } from '@/lib/database.types';
import { levelNotUpdated } from '@/lib/log-spray';
import { SprayPlanner } from '@/components/spray-planner/index';
import { SectionTabs, SPRAY_TABS } from '@/components/shell/section-tabs';
import { PageShell } from '@/components/ui/page-shell';

export const dynamic = 'force-dynamic';

/** How many days before it starts a resting crop's spray is named here. */
const SPRAY_JOB_AHEAD_DAYS = 7;

export default async function TankPage(props: PageProps<'/tank'>) {
  const sp = await props.searchParams;
  const cropsParam = typeof sp.crops === 'string' ? sp.crops : undefined;

  const weather = await fetchWeather().catch(() => null);

  const [
    crops,
    varieties,
    varietyStages,
    products,
    productIngredients,
    activeIngredients,
    cropGroups,
    cropUses,
    tankMixRules,
    { sprayEvents, sprayEventProducts, sprayEventCrops },
    { queuedSprays, queuedSprayProducts, queuedSprayCrops },
    inventory,
  ] = await Promise.all([
    fetchCrops({ activeOnly: true }),
    fetchVarieties(),
    fetchVarietyStages(),
    fetchProducts(),
    fetchProductIngredients(),
    fetchActiveIngredients(),
    fetchCropGroups(),
    fetchCropUses(),
    fetchTankMixRules(),
    fetchSprayHistory(),
    fetchQueuedSprays(),
    fetchInventory(),
  ]);

  const ingredientMap = buildIngredientRecord(productIngredients, activeIngredients);
  const inventoryProductIds = inventory.filter((i) => i.quantity > 0).map((i) => i.product_id);
  // Stages advance with the Holly Springs phenology calendar (manual overrides kept) so
  // the planner's bloom interlock and stage badges reflect today, not a stale snapshot.
  const effectiveStages = applyPhenology(varietyStages, varieties, crops, cropGroups, new Date());

  // Each crop's season state by the rule Today asks for a spray with, so the
  // list below says which crops need cover and which are resting.
  const now = new Date();
  const groupStage = groupStages(cropGroups, now);
  const ingredientsById = buildIngredientMap(productIngredients, activeIngredients);
  const groupName = new Map(cropGroups.map((g) => [g.id, g.name]));
  const seasonStates: Record<number, SeasonState> = {};
  // Each crop's status in the Crops list's own word, from the one helper.
  const statusWords: Record<number, string | null> = {};
  // And its stages, for the planner's bloom and dormancy rules: the browser
  // cannot work them out itself, since it does not know the hemisphere.
  const stagesByCrop: Record<number, PhenologicalStage[]> = {};
  for (const crop of crops) {
    const stages = cropStages(crop.id, varieties, effectiveStages, groupStage(crop.crop_group_id));
    stagesByCrop[crop.id] = stages;
    statusWords[crop.id] = cropStatusWord({
      name: crop.name,
      groupName: crop.crop_group_id ? (groupName.get(crop.crop_group_id) ?? null) : null,
      stages,
    });
    seasonStates[crop.id] = cropSeasonState({
      crop,
      stages,
      sprayEvents,
      sprayEventProducts,
      sprayEventCrops,
      products,
      ingredientMap: ingredientsById,
      precipHistory: weather?.precipHistory ?? [],
      now,
    });
  }

  // The resting crops' own sprays, which the season state above knows nothing
  // of: every one already open or about to start, not the first alone, since
  // an open one stays in front of the others for weeks.
  const resting = restingCrops(
    crops.map((crop) => ({ crop, stages: stagesByCrop[crop.id].map((stage) => ({ stage })) })),
    cropGroups
  );
  const seasonSprays = sprayJobs(resting, now)
    .filter((job) => job.daysAway <= SPRAY_JOB_AHEAD_DAYS)
    .map((job) => ({ job, weather: weather ? suitableDayText(weather, job.on, now) : null }));

  // Crops handed off from the Today dashboard ("Plan a spray") — validated
  // against the active crop list so a stale/invalid id is simply ignored.
  const validCropIds = new Set(crops.map((c) => c.id));
  const initialCropIds = (cropsParam ?? '')
    .split(',')
    .map((s) => parseInt(s, 10))
    .filter((n) => Number.isInteger(n) && validCropIds.has(n));

  return (
    <PageShell width="narrow" title="Spray" meta="Tank-mix builder">
      <SectionTabs tabs={SPRAY_TABS} />
      <SprayPlanner
        crops={crops}
        varieties={varieties}
        varietyStages={effectiveStages}
        products={products}
        cropGroups={cropGroups}
        cropUses={cropUses}
        tankMixRules={tankMixRules}
        ingredientMap={ingredientMap}
        sprayEvents={sprayEvents}
        sprayEventProducts={sprayEventProducts}
        sprayEventCrops={sprayEventCrops}
        precipHistory={weather?.precipHistory ?? []}
        weatherCurrent={weather?.current ?? null}
        weatherHourly={weather?.hourly ?? []}
        weatherDaily={weather?.daily ?? []}
        sprayWindows={weather ? findBestSprayWindows(weather.hourly, 5) : []}
        currentRating={weather ? getCurrentSprayRating(weather.current, weather.hourly) : null}
        queuedSprays={queuedSprays}
        queuedSprayProducts={queuedSprayProducts}
        queuedSprayCrops={queuedSprayCrops}
        inventoryProductIds={inventoryProductIds}
        inventoryData={inventory}
        usedSince={Object.fromEntries(levelNotUpdated(inventory, sprayEvents, sprayEventProducts))}
        initialCropIds={initialCropIds}
        seasonStates={seasonStates}
        statusWords={statusWords}
        cropStages={stagesByCrop}
        seasonSprays={seasonSprays}
      />
    </PageShell>
  );
}

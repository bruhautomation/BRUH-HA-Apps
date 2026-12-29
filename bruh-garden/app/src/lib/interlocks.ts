import { resistanceGroups } from '@/lib/resistance-groups';
import type {
  Product,
  ActiveIngredient,
  Crop,
  Variety,
  VarietyStage,
  SprayEvent,
  SprayEventProduct,
  SprayEventCrop,
  CropGroup,
  CropUse,
  PhenologicalStage,
  TankMixRule,
} from './database.types';
import { INTERLOCK } from '@/config/thresholds';
import { gardenStamp } from '@/lib/garden-clock';

export type InterlockSeverity = 'block' | 'warning';

export interface InterlockResult {
  severity: InterlockSeverity;
  rule: string;
  explanation: string;
}

export interface InterlockState {
  selectedProducts: Product[];
  selectedCropIds: number[];
  // Lookup maps
  crops: Crop[];
  cropGroups: CropGroup[];
  varieties: Variety[];
  varietyStages: VarietyStage[];
  productIngredientMap: Map<number, ActiveIngredient[]>;
  tankMixRules: TankMixRule[];
  cropUses: CropUse[];
  /**
   * Each crop's stages by crop id (`cropStages`): its varieties', or its group's
   * calendar stage for a crop with no varieties. From the server, which knows
   * which hemisphere the garden is in.
   */
  cropStages: Record<number, PhenologicalStage[]>;
  // History
  sprayEvents: SprayEvent[];
  sprayEventProducts: SprayEventProduct[];
  sprayEventCrops: SprayEventCrop[];
  // Optional full product catalog — lets the separation warning resolve
  // product brands when the conflicting product was applied earlier and is
  // no longer in selectedProducts.
  allProducts?: Product[];
  // Weather
  currentTemp: number | null;
  forecastHighTemp: number | null;
  windSpeed: number | null;
  hoursUntilRain: number | null;
  // Time
  now: Date;
}

/**
 * Evaluate all safety interlocks. Returns array of blocks and warnings.
 * Blocks prevent spraying. Warnings are shown but don't prevent it.
 */
export function evaluateInterlocks(state: InterlockState): InterlockResult[] {
  const results: InterlockResult[] = [];

  results.push(...checkPollinatorInterlock(state));
  results.push(...checkCaptanOnPears(state));
  results.push(...checkCopperAfterBudBreak(state));
  results.push(...checkCarbarylPostPetalFall(state));
  results.push(...checkFruitOnTheTree(state));
  results.push(...checkSulfurHighTemp(state));
  results.push(...checkStreptomycinOutsideBloom(state));
  results.push(...checkSingleSiteBare(state));
  results.push(...checkTankMixRules(state));
  results.push(...checkSeparationRules(state));
  results.push(...checkPHIViolation(state));
  results.push(...checkWeatherWarnings(state));
  results.push(...checkRotationWarnings(state));
  results.push(...checkMaxAppsWarning(state));

  return results;
}

// -- HARD BLOCKS --

function checkPollinatorInterlock(state: InterlockState): InterlockResult[] {
  const hasInsecticide = state.selectedProducts.some((p) => {
    const ingredients = state.productIngredientMap.get(p.id) || [];
    return ingredients.some((i) => i.type === 'insecticide');
  });
  if (!hasInsecticide) return [];

  // Check which varieties in the entire orchard are in bloom (orchard-wide
  // bloom block), and which crops with no varieties are by their group's
  // calendar. Index active crops + variety stages once so this is a single
  // O(n) pass rather than re-running the same `.find()` lookups twice.
  const activeCrops = state.crops.filter((c) => c.is_active);
  const activeCropIds = new Set(activeCrops.map((c) => c.id));
  const stageByVariety = new Map<number, string>();
  for (const s of state.varietyStages) {
    if (!stageByVariety.has(s.variety_id)) stageByVariety.set(s.variety_id, s.stage);
  }
  const withVarieties = new Set(state.varieties.map((v) => v.crop_id));
  const bloomNames = [
    ...state.varieties
      .filter((v) => activeCropIds.has(v.crop_id) && stageByVariety.get(v.id) === 'bloom')
      .map((v) => v.name),
    ...activeCrops
      .filter((c) => !withVarieties.has(c.id) && state.cropStages[c.id]?.includes('bloom'))
      .map((c) => c.name),
  ];

  if (bloomNames.length > 0) {
    return [
      {
        severity: 'block',
        rule: 'Pollinator interlock',
        explanation: `All insecticides blocked orchard-wide during bloom. Currently in bloom: ${bloomNames.join(', ')}.`,
      },
    ];
  }
  return [];
}

function checkCaptanOnPears(state: InterlockState): InterlockResult[] {
  const hasCaptanSelected = state.selectedProducts.some((p) => {
    const ingredients = state.productIngredientMap.get(p.id) || [];
    return ingredients.some((i) => i.name.toLowerCase() === 'captan');
  });
  if (!hasCaptanSelected) return [];

  const pearCrops = state.crops.filter(
    (c) => state.selectedCropIds.includes(c.id) && c.name.toLowerCase().includes('pear')
  );

  if (pearCrops.length > 0) {
    return [
      {
        severity: 'block',
        rule: 'Captan on pears',
        explanation:
          'Captan is phytotoxic to pears. Remove pears from this spray or choose a different fungicide.',
      },
    ];
  }
  return [];
}

function checkCopperAfterBudBreak(state: InterlockState): InterlockResult[] {
  const hasCopper = state.selectedProducts.some((p) => {
    const ingredients = state.productIngredientMap.get(p.id) || [];
    return ingredients.some((i) => i.name.toLowerCase().includes('copper'));
  });
  if (!hasCopper) return [];

  const cherryCrops = state.crops.filter(
    (c) => state.selectedCropIds.includes(c.id) && c.name.toLowerCase().includes('cherr')
  );
  if (cherryCrops.length === 0) return [];

  const pastDormant = cherryCrops.some((c) => state.cropStages[c.id]?.some((s) => s !== 'dormant'));

  if (pastDormant) {
    return [
      {
        severity: 'block',
        rule: 'Copper after bud break on cherries',
        explanation:
          'Copper is phytotoxic to cherries after dormancy. Remove cherries or switch products.',
      },
    ];
  }
  return [];
}

function checkCarbarylPostPetalFall(state: InterlockState): InterlockResult[] {
  const hasCarbaryl = state.selectedProducts.some((p) => {
    const ingredients = state.productIngredientMap.get(p.id) || [];
    return ingredients.some((i) => i.name.toLowerCase() === 'carbaryl');
  });
  if (!hasCarbaryl) return [];

  const appleCrops = state.crops.filter(
    (c) => state.selectedCropIds.includes(c.id) && c.name.toLowerCase().includes('apple')
  );
  if (appleCrops.length === 0) return [];

  // Check if any apple variety is within 30 days of petal fall
  const recentPetalFall = appleCrops.some((c) =>
    state.cropStages[c.id]?.some((s) => s === 'petal_fall' || s === 'fruit_set')
  );

  if (recentPetalFall) {
    return [
      {
        severity: 'block',
        rule: 'Carbaryl post-petal-fall',
        explanation:
          'Carbaryl causes excessive fruit thinning on apples within 30 days of petal fall.',
      },
    ];
  }
  return [];
}

/** The stages between fruit formation and harvest. */
const FRUIT_ON = new Set<PhenologicalStage>([
  'fruit_set',
  'green_fruit',
  'cover_spray',
  'pre_harvest',
  'harvest',
]);

/**
 * Why a label keeps this product off a crop while its fruit is on the tree, or
 * null. These labels give a stage and no number of days, so no pre-harvest
 * interval can say it.
 */
export function fruitStageLimit(
  ingredients: ActiveIngredient[] | undefined,
  crop: Crop,
  groupName: string | undefined,
  stages: PhenologicalStage[] | undefined
): string | null {
  if (!stages?.some((s) => FRUIT_ON.has(s))) return null;
  const holds = (name: string) => ingredients?.some((i) => i.name.toLowerCase() === name);
  if (holds('chlorothalonil') && groupName === 'Stone Fruit') {
    return `Chlorothalonil must not be applied to stone fruit between fruit formation and harvest (${crop.name}).`;
  }
  if (holds('permethrin') && crop.name.toLowerCase().includes('apple')) {
    return `Permethrin must not be applied to apples after petal fall (${crop.name}).`;
  }
  return null;
}

function checkFruitOnTheTree(state: InterlockState): InterlockResult[] {
  const results: InterlockResult[] = [];
  for (const crop of state.crops) {
    if (!state.selectedCropIds.includes(crop.id)) continue;
    const group = state.cropGroups.find((g) => g.id === crop.crop_group_id)?.name;
    for (const p of state.selectedProducts) {
      const explanation = fruitStageLimit(
        state.productIngredientMap.get(p.id),
        crop,
        group,
        state.cropStages[crop.id]
      );
      if (explanation) results.push({ severity: 'block', rule: 'Fruit on the tree', explanation });
    }
  }
  return results;
}

/** Sulfur itself, as a whole word: rimsulfuron and the other herbicides are not it. */
const holdsSulfur = (state: InterlockState, productId: number) =>
  (state.productIngredientMap.get(productId) || []).some((i) => /\bsulfur\b/i.test(i.name));

function checkSulfurHighTemp(state: InterlockState): InterlockResult[] {
  if (!state.selectedProducts.some((p) => holdsSulfur(state, p.id))) return [];

  const highTemp = state.forecastHighTemp ?? state.currentTemp;
  if (highTemp && highTemp > INTERLOCK.sulfurMaxTemp) {
    return [
      {
        severity: 'block',
        rule: 'Sulfur high temp',
        explanation: `Sulfur causes phytotoxicity above ${INTERLOCK.sulfurMaxTemp}\u00b0F. Forecast high: ${highTemp}\u00b0F.`,
      },
    ];
  }
  return [];
}

function checkStreptomycinOutsideBloom(state: InterlockState): InterlockResult[] {
  const hasStrep = state.selectedProducts.some((p) => {
    const ingredients = state.productIngredientMap.get(p.id) || [];
    return ingredients.some((i) => i.name.toLowerCase().includes('streptomycin'));
  });
  if (!hasStrep) return [];

  const pomeStone = state.crops.filter((c) => {
    if (!state.selectedCropIds.includes(c.id)) return false;
    const name = c.name.toLowerCase();
    return name.includes('apple') || name.includes('pear');
  });
  if (pomeStone.length === 0) return [];

  const allInBloom = pomeStone.every((c) => state.cropStages[c.id]?.includes('bloom'));

  if (!allInBloom) {
    return [
      {
        severity: 'block',
        rule: 'Streptomycin outside bloom',
        explanation: 'Streptomycin is labeled for fire blight control during bloom only.',
      },
    ];
  }
  return [];
}

function checkSingleSiteBare(state: InterlockState): InterlockResult[] {
  // A fungicide rule: a multi-site fungicide does nothing for an insecticide.
  const singleSiteProducts = state.selectedProducts.filter((p) => {
    const ingredients = state.productIngredientMap.get(p.id) || [];
    return ingredients.some((i) => i.is_single_site && i.type === 'fungicide');
  });
  if (singleSiteProducts.length === 0) return [];

  const hasMultiSite = state.selectedProducts.some((p) => {
    const ingredients = state.productIngredientMap.get(p.id) || [];
    return ingredients.some((i) => !i.is_single_site && i.type === 'fungicide');
  });

  if (!hasMultiSite) {
    const names = singleSiteProducts.map((p) => p.brand).join(', ');
    return [
      {
        severity: 'warning',
        rule: 'Resistance management',
        explanation: `${names} ${singleSiteProducts.length > 1 ? 'are' : 'is'} single-site. Consider adding a multi-site partner (e.g., Captan) to slow resistance development.`,
      },
    ];
  }
  return [];
}

function checkTankMixRules(state: InterlockState): InterlockResult[] {
  const results: InterlockResult[] = [];
  const selectedIds = state.selectedProducts.map((p) => p.id);

  for (const rule of state.tankMixRules) {
    if (rule.rule_type !== 'block') continue;
    const aSelected = selectedIds.includes(rule.product_a_id);
    const bSelected = selectedIds.includes(rule.product_b_id);
    if (aSelected && bSelected) {
      const prodA = state.selectedProducts.find((p) => p.id === rule.product_a_id);
      const prodB = state.selectedProducts.find((p) => p.id === rule.product_b_id);
      results.push({
        severity: 'block',
        rule: 'Tank mix incompatibility',
        explanation:
          rule.explanation ||
          `${prodA?.brand} and ${prodB?.brand} cannot be mixed in the same tank.`,
      });
    }
  }
  return results;
}

function checkSeparationRules(state: InterlockState): InterlockResult[] {
  const results: InterlockResult[] = [];
  const selectedIds = state.selectedProducts.map((p) => p.id);

  for (const rule of state.tankMixRules) {
    if (rule.rule_type !== 'separation') continue;
    if (!rule.separation_days) continue;

    // Check if one product is selected and the other was recently sprayed
    for (const selectedId of selectedIds) {
      const otherId =
        selectedId === rule.product_a_id
          ? rule.product_b_id
          : selectedId === rule.product_b_id
            ? rule.product_a_id
            : null;
      if (!otherId) continue;

      // Find last spray of the other product on any crop this mix goes on
      const lastSpray = findLastSprayOfProduct(otherId, state);
      if (!lastSpray) continue;

      const daysSince = daysSinceSpray(lastSpray, state.now);
      if (daysSince < rule.separation_days) {
        const selected = state.selectedProducts.find((p) => p.id === selectedId);
        const otherProduct = [...state.selectedProducts, ...getProductsFromEvents(state)].find(
          (p) => p.id === otherId
        );
        results.push({
          severity: 'block',
          rule: 'Separation interval',
          explanation:
            rule.explanation ||
            `${selected?.brand} requires ${rule.separation_days}-day separation from ${otherProduct?.brand || 'a recently applied product'}. Last applied ${daysSince} days ago.`,
        });
      }
    }
  }
  return results;
}

function checkPHIViolation(_state: InterlockState): InterlockResult[] {
  // This would need harvest date estimates from phenology_calendar.
  // For now, return empty — will be fully wired when phenology data is available.
  return [];
}

// -- SOFT WARNINGS --

function checkWeatherWarnings(state: InterlockState): InterlockResult[] {
  const results: InterlockResult[] = [];

  if (
    state.windSpeed &&
    state.windSpeed > INTERLOCK.windWarning &&
    state.windSpeed <= INTERLOCK.windBlock
  ) {
    results.push({
      severity: 'warning',
      rule: 'Marginal wind',
      explanation: `Wind speed ${state.windSpeed} mph — spray effectiveness may be reduced.`,
    });
  }
  // A warning, not a block: it is the wind right now, and the mix may be for
  // tomorrow, or already on the trees and only being written down.
  if (state.windSpeed && state.windSpeed > INTERLOCK.windBlock) {
    results.push({
      severity: 'warning',
      rule: 'High wind',
      explanation: `Wind speed ${state.windSpeed} mph now — too windy to spray safely. Wait for it to drop.`,
    });
  }
  // 0 is rain due within the hour (`hoursUntilRain`).
  if (state.hoursUntilRain !== null && state.hoursUntilRain <= 24) {
    const n = state.hoursUntilRain;
    results.push({
      severity: 'warning',
      rule: 'Rain approaching',
      explanation: `Rain expected ${n < 1 ? 'within the hour' : `in ${n} hour${n === 1 ? '' : 's'}`}. Ensure products are rain-fast before then.`,
    });
  }
  if (state.currentTemp !== null) {
    if (state.currentTemp < INTERLOCK.tempLowWarning) {
      results.push({
        severity: 'warning',
        rule: 'Low temperature',
        explanation: `Current temp ${state.currentTemp}\u00b0F — some products may not be effective below ${INTERLOCK.tempLowWarning}\u00b0F.`,
      });
    }
    if (state.currentTemp > INTERLOCK.tempHighWarning) {
      results.push({
        severity: 'warning',
        rule: 'High temperature',
        explanation: `Current temp ${state.currentTemp}\u00b0F — phytotoxicity risk increases above ${INTERLOCK.tempHighWarning}\u00b0F.`,
      });
    }
  }

  // Each product's own temperature range, where its label gives one. Sulfur is
  // left to its own rule above, which blocks.
  const high = state.forecastHighTemp ?? state.currentTemp;
  for (const p of state.selectedProducts) {
    if (p.temp_min != null && state.currentTemp !== null && state.currentTemp < p.temp_min) {
      results.push({
        severity: 'warning',
        rule: 'Too cold for the product',
        explanation: `${p.brand} is for ${p.temp_min}\u00b0F and warmer. It is ${state.currentTemp}\u00b0F now.`,
      });
    }
    if (p.temp_max != null && !holdsSulfur(state, p.id) && high !== null && high > p.temp_max) {
      results.push({
        severity: 'warning',
        rule: 'Too hot for the product',
        explanation: `${p.brand} is for ${p.temp_max}\u00b0F and cooler. Forecast high: ${high}\u00b0F.`,
      });
    }
  }

  return results;
}

function checkRotationWarnings(state: InterlockState): InterlockResult[] {
  const results: InterlockResult[] = [];

  for (const product of state.selectedProducts) {
    for (const group of resistanceGroups(state.productIngredientMap.get(product.id) || [])) {
      // Count consecutive uses of same group on each selected crop
      for (const cropId of state.selectedCropIds) {
        const count = countConsecutiveGroupUses(group.label, cropId, state);
        if (count >= 2) {
          // This would be the 3rd consecutive use
          const crop = state.crops.find((c) => c.id === cropId);
          results.push({
            severity: 'warning',
            rule: 'FRAC/IRAC rotation',
            explanation: `${group.label} has been used ${count} times consecutively on ${crop?.name}. Adding another increases resistance risk.`,
          });
        }
      }
    }
  }

  return results;
}

/** The label's most applications in a season, counted per crop over this garden year. */
function checkMaxAppsWarning(state: InterlockState): InterlockResult[] {
  const results: InterlockResult[] = [];
  for (const product of state.selectedProducts) {
    for (const cropId of state.selectedCropIds) {
      const crop = state.crops.find((c) => c.id === cropId);
      if (!crop) continue;
      const max = state.cropUses.find(
        (cu) => cu.product_id === product.id && cu.crop_group_id === crop.crop_group_id
      )?.max_apps_per_season;
      if (max == null) continue;
      const used = seasonApplications(
        product.id,
        cropId,
        state,
        gardenStamp(state.now).slice(0, 10)
      );
      if (used >= max) {
        results.push({
          severity: 'warning',
          rule: 'Label maximum reached',
          explanation: `${product.brand} has been used ${used} of ${max} time${max === 1 ? '' : 's'} its label allows on ${crop.name} this season. Choose another product.`,
        });
      }
    }
  }
  return results;
}

/** How many sprays of a product a crop has had this calendar year, up to `today`. */
export function seasonApplications(
  productId: number,
  cropId: number,
  history: Pick<InterlockState, 'sprayEvents' | 'sprayEventProducts' | 'sprayEventCrops'>,
  today: string
): number {
  const withProduct = new Set(
    history.sprayEventProducts
      .filter((ep) => ep.product_id === productId)
      .map((ep) => ep.spray_event_id)
  );
  const onCrop = new Set(
    history.sprayEventCrops.filter((ec) => ec.crop_id === cropId).map((ec) => ec.spray_event_id)
  );
  return history.sprayEvents.filter(
    (e) =>
      withProduct.has(e.id) &&
      onCrop.has(e.id) &&
      e.date.slice(0, 4) === today.slice(0, 4) &&
      e.date.slice(0, 10) <= today
  ).length;
}

// -- HELPERS --

/** The newest spray of a product, up to today, on one of the selected crops. */
function findLastSprayOfProduct(productId: number, state: InterlockState): SprayEvent | null {
  const eventIds = new Set(
    state.sprayEventProducts
      .filter((ep) => ep.product_id === productId)
      .map((ep) => ep.spray_event_id)
  );
  const onSelected = new Set(
    state.sprayEventCrops
      .filter((ec) => state.selectedCropIds.includes(ec.crop_id))
      .map((ec) => ec.spray_event_id)
  );

  const events = state.sprayEvents
    .filter((e) => eventIds.has(e.id) && onSelected.has(e.id) && daysSinceSpray(e, state.now) >= 0)
    .sort((a, b) => new Date(b.date).getTime() - new Date(a.date).getTime());

  return events[0] || null;
}

function getProductsFromEvents(state: InterlockState): Product[] {
  // Resolve sprayed product IDs to full product rows when the caller passed
  // allProducts. Without it, we silently return nothing — the caller falls
  // back to a generic message.
  if (!state.allProducts || state.allProducts.length === 0) return [];
  const sprayedIds = new Set(state.sprayEventProducts.map((ep) => ep.product_id));
  return state.allProducts.filter((p) => sprayedIds.has(p.id));
}

/** Whole calendar days since a spray, on the garden's own calendar. */
function daysSinceSpray(event: SprayEvent, now: Date): number {
  const noon = (day: string) => Date.parse(`${day.slice(0, 10)}T12:00:00Z`);
  return Math.round((noon(gardenStamp(now)) - noon(event.date)) / 86400000);
}

/** `group`: a `ResistanceGroup`'s label, so IRAC 5 is never counted as FRAC 5. */
function countConsecutiveGroupUses(group: string, cropId: number, state: InterlockState): number {
  // Get spray events for this crop, sorted most recent first
  const cropEventIds = new Set(
    state.sprayEventCrops.filter((ec) => ec.crop_id === cropId).map((ec) => ec.spray_event_id)
  );
  const events = state.sprayEvents
    .filter((e) => cropEventIds.has(e.id))
    .sort((a, b) => new Date(b.date).getTime() - new Date(a.date).getTime());

  let count = 0;
  for (const event of events) {
    const prods = state.sprayEventProducts.filter((ep) => ep.spray_event_id === event.id);
    const usedGroup = prods.some((ep) => {
      const ingredients = state.productIngredientMap.get(ep.product_id) || [];
      return resistanceGroups(ingredients).some((g) => g.label === group);
    });
    if (usedGroup) {
      count++;
    } else {
      break; // Streak broken
    }
  }
  return count;
}

import type {
  Crop,
  Product,
  ActiveIngredient,
  CropGroup,
  CropUse,
  TankMixRule,
  SprayEvent,
  SprayEventProduct,
  SprayEventCrop,
  IngredientType,
  PhenologicalStage,
} from './database.types';
import { getSprayRecordsForCrop, computeCoverage } from './protection';
import { ACTIVE_PRODUCT_IDS } from '@/config/active-products';
import { calculateDose } from './dose';
import { fruitStageLimit } from './interlocks';

export interface CropNeed {
  crop: Crop;
  cropGroup: CropGroup | undefined;
  urgency: 'red' | 'yellow' | 'green' | 'none';
  fungicideStatus: 'red' | 'yellow' | 'green' | null;
  insecticideStatus: 'red' | 'yellow' | 'green' | null;
  needsFungicide: boolean;
  needsInsecticide: boolean;
  inBloom: boolean;
  /** Every stage the crop is in is dormant: nothing green for a spray to burn. */
  dormant: boolean;
}

export interface MixProduct {
  product: Product;
  ingredients: ActiveIngredient[];
  coverageType: IngredientType;
  rateMin: number | null;
  rateMax: number | null;
  rateUnit: string;
  suggestedRate: number;
  role: 'multi-site' | 'single-site' | 'insecticide';
}

export interface MixPlan {
  id: string;
  crops: Crop[];
  cropGroupId: number; // primary group (for backwards compat)
  cropGroupIds: number[]; // all groups in this merged mix
  cropGroupName: string;
  products: MixProduct[];
  coverageTypes: IngredientType[];
}

export interface AlternativeProduct {
  product: Product;
  ingredients: ActiveIngredient[];
  coverageType: IngredientType;
  rateMin: number | null;
  rateMax: number | null;
  rateUnit: string;
  role: 'multi-site' | 'single-site' | 'insecticide';
  reason: string;
  blocked: boolean;
  blockReason?: string;
}

interface PlannerData {
  crops: Crop[];
  products: Product[];
  cropGroups: CropGroup[];
  cropUses: CropUse[];
  tankMixRules: TankMixRule[];
  ingredientMap: Map<number, ActiveIngredient[]>;
  sprayEvents: SprayEvent[];
  sprayEventProducts: SprayEventProduct[];
  sprayEventCrops: SprayEventCrop[];
  precipHistory: Array<{ time: string; precipitation: number }>;
  inventoryProductIds?: number[]; // If set, only use products from inventory
  /**
   * Each crop's stages by crop id (`cropStages`): its varieties', or its group's
   * calendar stage for a crop with no varieties. Worked out on the server, which
   * is the half that knows which hemisphere the garden is in.
   */
  cropStages: Record<number, PhenologicalStage[]>;
}

const hasType = (ings: ActiveIngredient[] | undefined, type: IngredientType) =>
  (ings ?? []).some((i) => i.type === type);

const hasCaptan = (ings: ActiveIngredient[] | undefined) =>
  (ings ?? []).some((i) => i.name.toLowerCase() === 'captan');

/** An ingredient both products hold, which mixing them would put on twice. */
const sharedIngredient = (a: ActiveIngredient[] | undefined, b: ActiveIngredient[] | undefined) =>
  (a ?? []).find((i) => (b ?? []).some((o) => o.id === i.id));

/**
 * A label use that goes on the plant out of a sprayer. A soil drench, a
 * granule, or a perimeter treatment of a building is on the label too, but it
 * is not something to put in a foliar tank mix, so the planner never offers it.
 */
const isFoliarUse = (cu: CropUse) =>
  !/drench|granular|perimeter/i.test(
    `${cu.rate_unit} ${cu.growth_stage_restrictions ?? ''} ${cu.restrictions_text ?? ''}`
  );

/**
 * The most a label allows on a plant in leaf, for a product whose range in the
 * catalog also holds a stronger dormant rate. Horticultural oil (114) reads
 * "Dormant/delayed dormant: 5 tbsp/gal. Summer/foliar: 2-3 tbsp/gal" on every
 * use, stored as 2-5; the stronger rate burns leaves.
 */
const IN_LEAF_RATE_MAX: Record<number, number> = { 114: 3 };

/**
 * The label maximum to start a product at on crops of these groups: the lowest
 * of their label rows, compared as doses because one product's rows need not
 * share a unit. Null when the product has no label row for any of them; a null
 * rate when the rows give none.
 */
export function labelRate(
  cropUses: CropUse[],
  productId: number,
  groupIds: Array<number | null>,
  inLeaf: boolean
): { rate: number | null; unit: string } | null {
  const uses = cropUses.filter(
    (u) => u.product_id === productId && groupIds.includes(u.crop_group_id)
  );
  if (uses.length === 0) return null;
  const leafMax = inLeaf ? IN_LEAF_RATE_MAX[productId] : undefined;
  let lowest: { rate: number; unit: string; dose: number } | null = null;
  for (const u of uses) {
    const max = u.rate_max ?? u.rate_min;
    if (max == null) continue;
    const rate = leafMax != null ? Math.min(max, leafMax) : max;
    const { ratePerGallon, notFoliar } = calculateDose(rate, u.rate_unit, 1);
    const dose = notFoliar ? Infinity : ratePerGallon;
    if (!lowest || dose < lowest.dose) lowest = { rate, unit: u.rate_unit, dose };
  }
  return lowest
    ? { rate: lowest.rate, unit: lowest.unit }
    : { rate: null, unit: uses[0].rate_unit };
}

/**
 * Analyze crop coverage needs.
 */
export function analyzeCropNeeds(selectedCropIds: number[], data: PlannerData): CropNeed[] {
  const now = new Date();

  return selectedCropIds
    .map((cropId) => {
      const crop = data.crops.find((c) => c.id === cropId)!;
      const stages = data.cropStages[cropId] ?? [];
      const inBloom = stages.includes('bloom');
      const dormant = stages.length > 0 && stages.every((s) => s === 'dormant');

      const sprayRecords = getSprayRecordsForCrop(
        cropId,
        data.sprayEvents,
        data.sprayEventProducts,
        data.sprayEventCrops,
        data.products,
        data.ingredientMap
      );

      const fCov = computeCoverage(sprayRecords, 'fungicide', now, data.precipHistory);
      const iCov = computeCoverage(sprayRecords, 'insecticide', now, data.precipHistory);

      const fStatus = fCov?.status ?? null;
      const iStatus = iCov?.status ?? null;

      // Never sprayed counts as needing it for a type the crop is monitored for
      // (Today's `sprayMissing`), so the planner offers what Today asked for. A
      // crop monitored for neither is still offered a fungicide.
      const needsFungicide =
        fStatus === 'red' ||
        fStatus === 'yellow' ||
        (fStatus === null && (crop.track_fungicide || !crop.track_insecticide));
      const needsInsecticide =
        (iStatus === 'red' || (iStatus === null && crop.track_insecticide)) && !inBloom;

      const urgency: CropNeed['urgency'] =
        fStatus === 'red' || iStatus === 'red'
          ? 'red'
          : fStatus === 'yellow' || iStatus === 'yellow'
            ? 'yellow'
            : fStatus === 'green' || iStatus === 'green'
              ? 'green'
              : 'none';

      return {
        crop,
        cropGroup: data.cropGroups.find((g) => g.id === crop.crop_group_id),
        urgency,
        fungicideStatus: fStatus,
        insecticideStatus: iStatus,
        needsFungicide,
        needsInsecticide,
        inBloom,
        dormant,
      };
    })
    .sort((a, b) => {
      const order = { red: 0, yellow: 1, none: 2, green: 3 };
      return order[a.urgency] - order[b.urgency];
    });
}

/**
 * Generate recommended mix plans that MINIMIZE the number of tank mixes.
 *
 * Strategy:
 * 1. For each crop group that needs spraying, determine ideal products.
 * 2. Find groups that can share the exact same products (because those
 *    products are labeled for all those groups). Merge them into one mix.
 * 3. Groups that can't share get their own mix.
 *
 * This means if Pome Fruit and Stone Fruit both need Captan + Immunox,
 * and both products are labeled for both groups, it's one tank mix.
 */
export function generateMixPlans(
  needs: CropNeed[],
  data: PlannerData,
  overrides: Map<string, number> = new Map()
): MixPlan[] {
  // Filter crop uses to only products in inventory (if set), and always exclude
  // deactivated products so the planner never suggests something the user can't
  // act on.
  const activeCropUses = data.cropUses.filter(
    (cu) => ACTIVE_PRODUCT_IDS.has(cu.product_id) && isFoliarUse(cu)
  );
  const availableCropUses =
    data.inventoryProductIds && data.inventoryProductIds.length > 0
      ? activeCropUses.filter((cu) => data.inventoryProductIds!.includes(cu.product_id))
      : activeCropUses;

  // Group crops by crop_group_id
  const grouped = new Map<number, CropNeed[]>();
  for (const cn of needs) {
    if (!cn.needsFungicide && !cn.needsInsecticide) continue;
    const gid = cn.crop.crop_group_id;
    if (!gid) continue;
    grouped.set(gid, [...(grouped.get(gid) ?? []), cn]);
  }

  // For each group, determine the ideal product set
  interface GroupPlan {
    groupId: number;
    groupName: string;
    crops: CropNeed[];
    productIds: number[]; // sorted product IDs for this group
    products: MixProduct[];
    coverageTypes: IngredientType[];
    hasPear: boolean;
  }

  const groupPlans: GroupPlan[] = [];

  for (const [groupId, groupCrops] of grouped) {
    const needsFungicide = groupCrops.some((c) => c.needsFungicide);
    const needsInsecticide = groupCrops.some((c) => c.needsInsecticide);
    const anyBloom = groupCrops.some((c) => c.inBloom);
    const hasPear = groupCrops.some((c) => c.crop.name.toLowerCase().includes('pear'));
    const group = data.cropGroups.find((g) => g.id === groupId);

    const planProducts: MixProduct[] = [];
    // Never the first pick: a product its label keeps off fruit that is on the tree.
    const notNow = (cu: CropUse) =>
      groupCrops.some((c) =>
        fruitStageLimit(
          data.ingredientMap.get(cu.product_id),
          c.crop,
          group?.name,
          data.cropStages[c.crop.id]
        )
      );

    if (needsFungicide) {
      // A plain fungicide before a combination spray: one with an insecticide in
      // it is only taken when nothing else in stock will do.
      const fungicideUses = availableCropUses
        .filter(
          (cu) =>
            cu.crop_group_id === groupId &&
            hasType(data.ingredientMap.get(cu.product_id), 'fungicide')
        )
        .sort(
          (a, b) =>
            Number(hasType(data.ingredientMap.get(a.product_id), 'insecticide')) -
            Number(hasType(data.ingredientMap.get(b.product_id), 'insecticide'))
        );

      const multiSiteOverride = overrides.get(`${groupId}-multi-site`);
      const singleSiteOverride = overrides.get(`${groupId}-single-site`);

      const multiSiteUse = multiSiteOverride
        ? fungicideUses.find((cu) => cu.product_id === multiSiteOverride)
        : findBestMultiSite(
            fungicideUses.filter((cu) => !notNow(cu)),
            data,
            hasPear
          );

      if (multiSiteUse) {
        const product = data.products.find((p) => p.id === multiSiteUse!.product_id)!;
        planProducts.push({
          product,
          ingredients: data.ingredientMap.get(product.id) ?? [],
          coverageType: 'fungicide',
          rateMin: multiSiteUse.rate_min,
          rateMax: multiSiteUse.rate_max,
          rateUnit: multiSiteUse.rate_unit,
          suggestedRate: multiSiteUse.rate_max ?? multiSiteUse.rate_min ?? 1,
          role: 'multi-site',
        });
      }

      const singleSiteUse = singleSiteOverride
        ? fungicideUses.find((cu) => cu.product_id === singleSiteOverride)
        : findBestSingleSite(
            // The partner is an extra: not one that brings an insecticide nobody
            // asked for, or one that bloom holds back.
            fungicideUses.filter(
              (cu) =>
                !notNow(cu) &&
                ((needsInsecticide && !anyBloom) ||
                  !hasType(data.ingredientMap.get(cu.product_id), 'insecticide'))
            ),
            data,
            multiSiteUse?.product_id ?? null
          );

      if (singleSiteUse && multiSiteUse) {
        if (!isBlocked(multiSiteUse.product_id, singleSiteUse.product_id, data.tankMixRules)) {
          const product = data.products.find((p) => p.id === singleSiteUse!.product_id)!;
          planProducts.push({
            product,
            ingredients: data.ingredientMap.get(product.id) ?? [],
            coverageType: 'fungicide',
            rateMin: singleSiteUse.rate_min,
            rateMax: singleSiteUse.rate_max,
            rateUnit: singleSiteUse.rate_unit,
            suggestedRate: singleSiteUse.rate_max ?? singleSiteUse.rate_min ?? 1,
            role: 'single-site',
          });
        }
      }
    }

    // A combination spray already in the mix is the insecticide too.
    if (
      needsInsecticide &&
      !anyBloom &&
      !planProducts.some((p) => hasType(p.ingredients, 'insecticide'))
    ) {
      const insecticideUses = availableCropUses.filter(
        (cu) =>
          cu.crop_group_id === groupId &&
          hasType(data.ingredientMap.get(cu.product_id), 'insecticide') &&
          !(hasPear && hasCaptan(data.ingredientMap.get(cu.product_id)))
      );
      const insecticideOverride = overrides.get(`${groupId}-insecticide`);
      // One that can share the tank with what is already in it, and does not
      // bring the same ingredient a second time.
      const fits = insecticideUses.filter(
        (cu) =>
          !notNow(cu) &&
          !planProducts.some(
            (p) =>
              isBlocked(cu.product_id, p.product.id, data.tankMixRules) ||
              sharedIngredient(data.ingredientMap.get(cu.product_id), p.ingredients)
          )
      );
      const use = insecticideOverride
        ? insecticideUses.find((cu) => cu.product_id === insecticideOverride)
        : (fits.find((cu) => !hasType(data.ingredientMap.get(cu.product_id), 'fungicide')) ??
          fits[0]);
      if (use) {
        const product = data.products.find((p) => p.id === use.product_id)!;
        planProducts.push({
          product,
          ingredients: data.ingredientMap.get(product.id) ?? [],
          coverageType: 'insecticide',
          rateMin: use.rate_min,
          rateMax: use.rate_max,
          rateUnit: use.rate_unit,
          suggestedRate: use.rate_max ?? use.rate_min ?? 1,
          role: 'insecticide',
        });
      }
    }

    if (planProducts.length > 0) {
      groupPlans.push({
        groupId,
        groupName: group?.name ?? 'Unknown',
        crops: groupCrops,
        productIds: planProducts.map((p) => p.product.id).sort((a, b) => a - b),
        products: planProducts,
        // What the products really cover: a need nothing in stock can meet in
        // this tank is not claimed.
        coverageTypes: (['fungicide', 'insecticide'] as const).filter((t) =>
          planProducts.some((p) => hasType(p.ingredients, t))
        ),
        hasPear,
      });
    }
  }

  // ── Merge groups that use the same products ──
  // Two groups can merge if:
  //   1. They selected the same product IDs
  //   2. Every product is actually labeled for ALL the groups being merged
  const merged: MixPlan[] = [];
  const used = new Set<number>(); // groupIds already merged

  for (let i = 0; i < groupPlans.length; i++) {
    if (used.has(groupPlans[i].groupId)) continue;
    const base = groupPlans[i];
    const productKey = base.productIds.join(',');

    // Find other groups with the same product set that can merge
    const compatible = [base];
    for (let j = i + 1; j < groupPlans.length; j++) {
      if (used.has(groupPlans[j].groupId)) continue;
      const candidate = groupPlans[j];
      const candKey = candidate.productIds.join(',');

      if (candKey === productKey) {
        // Verify every product is labeled for the candidate's group too, at a
        // rate in the same unit (or the two ranges cannot be compared).
        const allLabeled = base.products.every((bp) =>
          data.cropUses.some(
            (cu) =>
              cu.product_id === bp.product.id &&
              cu.crop_group_id === candidate.groupId &&
              cu.rate_unit === bp.rateUnit
          )
        );
        if (allLabeled) {
          compatible.push(candidate);
          used.add(candidate.groupId);
        }
      }
    }
    used.add(base.groupId);

    // Build the merged plan
    const allCrops = compatible.flatMap((g) => g.crops.map((c) => c.crop));
    const allGroupIds = compatible.map((g) => g.groupId);
    const groupNames = compatible.map((g) => g.groupName);
    const coverageTypes = [
      ...new Set(compatible.flatMap((g) => g.coverageTypes)),
    ] as IngredientType[];

    // For rates, find the SAFE OVERLAP across all groups:
    //   - rateMin = highest minimum (safe for the most sensitive crop)
    //   - rateMax = lowest maximum (don't exceed any label max)
    //   - suggestedRate = midpoint of the overlap, biased slightly high for efficacy
    const inLeaf = compatible.some((g) => g.crops.some((c) => !c.dormant));
    const mergedProducts: MixProduct[] = base.products.map((bp) => {
      const allUses = allGroupIds.flatMap((gid) =>
        data.cropUses.filter((cu) => cu.product_id === bp.product.id && cu.crop_group_id === gid)
      );
      const mins = allUses.map((u) => u.rate_min ?? 0).filter((v) => v > 0);
      const maxes = allUses.map((u) => u.rate_max).filter((v): v is number => v != null);
      const leafMax = inLeaf ? IN_LEAF_RATE_MAX[bp.product.id] : undefined;
      if (leafMax != null) maxes.push(leafMax);

      const safeMax = maxes.length > 0 ? Math.min(...maxes) : bp.rateMax;
      let safeMin = mins.length > 0 ? Math.max(...mins) : bp.rateMin;
      // One label's rate can be all above another's: no crop's maximum is passed.
      if (safeMin != null && safeMax != null) safeMin = Math.min(safeMin, safeMax);

      // Suggested rate: 2/3 of the safe range (biased toward higher efficacy but within limits)
      let suggested: number;
      if (safeMin != null && safeMax != null) {
        suggested = safeMin + (safeMax - safeMin) * 0.67;
      } else {
        suggested = safeMax ?? safeMin ?? bp.suggestedRate;
      }

      return {
        ...bp,
        rateMin: safeMin,
        rateMax: isFinite(safeMax ?? Infinity) ? safeMax : bp.rateMax,
        suggestedRate: Math.round(suggested * 100) / 100,
      };
    });

    merged.push({
      id: `mix-${allGroupIds.join('-')}`,
      crops: allCrops,
      cropGroupId: base.groupId,
      cropGroupIds: allGroupIds,
      cropGroupName: groupNames.join(' + '),
      products: mergedProducts,
      coverageTypes,
    });
  }

  return merged;
}

/**
 * Get alternative products for a specific role in a mix.
 * For merged mixes, the product must be labeled for ALL groups.
 */
export function getAlternatives(
  groupIds: number[],
  role: MixProduct['role'],
  currentProductId: number,
  otherProductIds: number[],
  data: PlannerData,
  hasPear: boolean
): AlternativeProduct[] {
  const type: IngredientType = role === 'insecticide' ? 'insecticide' : 'fungicide';

  // Find products labeled for the first group, restricted to the active set
  const candidateProductIds = new Set(
    data.cropUses
      .filter(
        (cu) =>
          ACTIVE_PRODUCT_IDS.has(cu.product_id) &&
          isFoliarUse(cu) &&
          cu.crop_group_id === groupIds[0] &&
          hasType(data.ingredientMap.get(cu.product_id), type)
      )
      .map((cu) => cu.product_id)
  );

  // Filter to only products labeled for ALL groups in this mix
  const validProductIds = [...candidateProductIds].filter((pid) =>
    groupIds.every((gid) =>
      data.cropUses.some((cu) => cu.product_id === pid && cu.crop_group_id === gid)
    )
  );

  const alternatives: AlternativeProduct[] = [];

  for (const pid of validProductIds) {
    if (pid === currentProductId) continue;

    const product = data.products.find((p) => p.id === pid);
    if (!product) continue;

    const ings = data.ingredientMap.get(product.id) ?? [];
    const isSingleSite = !ings.some((i) => i.type === 'fungicide' && !i.is_single_site);

    if (role === 'multi-site' && isSingleSite) continue;
    if (role === 'single-site' && !isSingleSite) continue;

    let blocked = false;
    let blockReason = '';
    for (const otherId of otherProductIds) {
      if (isBlocked(product.id, otherId, data.tankMixRules)) {
        const other = data.products.find((p) => p.id === otherId);
        blocked = true;
        blockReason = `Incompatible with ${other?.brand ?? 'another product'} in this mix`;
        break;
      }
      const twice = sharedIngredient(ings, data.ingredientMap.get(otherId));
      if (twice) {
        const other = data.products.find((p) => p.id === otherId);
        blocked = true;
        blockReason = `Also holds ${twice.name}, which ${other?.brand ?? 'another product'} in this mix already has`;
        break;
      }
    }

    if (hasPear && hasCaptan(ings)) {
      blocked = true;
      blockReason = 'Captan is phytotoxic to pears';
    }

    // Use rate from first group for display
    const use = data.cropUses.find(
      (cu) => cu.product_id === pid && cu.crop_group_id === groupIds[0]
    );

    const fracGroup = ings.find((i) => i.frac_irac_hrac_group)?.frac_irac_hrac_group;
    let reason = product.brand;
    if (fracGroup) reason += ` (Group ${fracGroup})`;
    if (ings[0]?.mode_of_action) reason += ` — ${ings[0].mode_of_action}`;

    alternatives.push({
      product,
      ingredients: ings,
      coverageType: type,
      rateMin: use?.rate_min ?? null,
      rateMax: use?.rate_max ?? null,
      rateUnit: use?.rate_unit ?? 'fl oz/gal',
      role,
      reason,
      blocked,
      blockReason,
    });
  }

  alternatives.sort((a, b) => {
    if (a.blocked !== b.blocked) return a.blocked ? 1 : -1;
    return a.product.brand.localeCompare(b.product.brand);
  });

  return alternatives;
}

// ── Helpers ──

function findBestMultiSite(
  uses: CropUse[],
  data: PlannerData,
  hasPear: boolean
): CropUse | undefined {
  return uses.find((cu) => {
    const ings = data.ingredientMap.get(cu.product_id) ?? [];
    const isMultiSite = ings.some((i) => !i.is_single_site && i.type === 'fungicide');
    if (!isMultiSite) return false;
    if (hasPear && hasCaptan(ings)) return false;
    return true;
  });
}

function findBestSingleSite(
  uses: CropUse[],
  data: PlannerData,
  multiSiteProductId: number | null
): CropUse | undefined {
  return uses.find((cu) => {
    const ings = data.ingredientMap.get(cu.product_id) ?? [];
    const isSingleSite = ings.some((i) => i.is_single_site && i.type === 'fungicide');
    if (!isSingleSite) return false;
    if (multiSiteProductId && isBlocked(cu.product_id, multiSiteProductId, data.tankMixRules))
      return false;
    // A product that is multi-site and single-site at once is already the first pick.
    if (cu.product_id === multiSiteProductId) return false;
    return true;
  });
}

function isBlocked(a: number, b: number, rules: TankMixRule[]): boolean {
  return rules.some(
    (r) =>
      r.rule_type === 'block' &&
      ((r.product_a_id === a && r.product_b_id === b) ||
        (r.product_b_id === a && r.product_a_id === b))
  );
}

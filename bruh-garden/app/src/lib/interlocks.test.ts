// @vitest-environment node
//
// The planner's safety gate, driven with the catalog the app ships: what must
// be blocked is blocked, whatever half of a combination spray it hides in.
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { evaluateInterlocks, type InterlockState } from './interlocks';
import { generateMixPlans, analyzeCropNeeds } from './mix-planner';
import { buildIngredientMap } from './queries';

const T = JSON.parse(
  readFileSync(path.join(__dirname, '..', '..', 'seed', 'catalog.json'), 'utf8')
).tables;
const ingredients = buildIngredientMap(T.product_ingredients, T.active_ingredients);
const apples = {
  id: 1,
  name: 'Apples',
  crop_group_id: 1,
  is_active: true,
  track_fungicide: true,
  track_insecticide: true,
} as InterlockState['crops'][number];
const peaches = { ...apples, name: 'Peaches', crop_group_id: 2 };

function rules(productIds: number[], over: Partial<InterlockState> = {}) {
  return evaluateInterlocks({
    selectedProducts: T.products.filter((p: { id: number }) => productIds.includes(p.id)),
    selectedCropIds: [1],
    crops: [apples],
    cropGroups: T.crop_groups,
    varieties: [],
    varietyStages: [],
    cropStages: { 1: ['bud_break'] },
    productIngredientMap: ingredients,
    tankMixRules: T.tank_mix_rules,
    cropUses: T.crop_uses,
    sprayEvents: [],
    sprayEventProducts: [],
    sprayEventCrops: [],
    currentTemp: null,
    forecastHighTemp: null,
    windSpeed: null,
    hoursUntilRain: null,
    now: new Date('2026-04-14T16:00:00Z'),
    ...over,
  });
}
const blocks = (productIds: number[], over?: Partial<InterlockState>) =>
  rules(productIds, over)
    .filter((r) => r.severity === 'block')
    .map((r) => r.rule);

describe('the planner safety gate', () => {
  it('blocks an insecticide in bloom, in a combination spray and on a crop with no varieties too', () => {
    const bloom = { cropStages: { 1: ['bloom' as const] } };
    // Malathion, then sprays that pair an insecticide with a fungicide.
    for (const id of [256, 242, 252, 152]) {
      expect(blocks([id], bloom)).toContain('Pollinator interlock');
      expect(blocks([id])).not.toContain('Pollinator interlock');
    }
    expect(blocks([1], bloom)).toEqual([]);
  });

  it('blocks oil with captan or sulfur, and sulfur within 14 days of oil on the same crop', () => {
    expect(blocks([1, 114])).toEqual(['Tank mix incompatibility']);
    expect(blocks([4, 114])).toEqual(['Tank mix incompatibility']);
    // Neem oil is an oil too.
    expect(blocks([1, 237])).toEqual(['Tank mix incompatibility']);
    expect(blocks([4, 237])).toEqual(['Tank mix incompatibility']);
    const oilOn = (date: string, crop: number) =>
      ({
        sprayEvents: [{ id: 1, date }],
        sprayEventProducts: [{ spray_event_id: 1, product_id: 114 }],
        sprayEventCrops: [{ spray_event_id: 1, crop_id: crop }],
      }) as unknown as Partial<InterlockState>;
    expect(blocks([4], oilOn('2026-04-01', 1))).toEqual(['Separation interval']);
    expect(blocks([4], oilOn('2026-03-31', 1))).toEqual([]);
    expect(blocks([4], oilOn('2026-04-01', 2))).toEqual([]);
  });

  it('blocks sulfur in heat and warns of the wind', () => {
    expect(blocks([4], { forecastHighTemp: 94 })).toEqual(['Sulfur high temp']);
    expect(blocks([152], { forecastHighTemp: 94 })).toEqual(['Sulfur high temp']);
    // Rimsulfuron is a turf herbicide, not sulfur.
    expect(rules([195], { forecastHighTemp: 94 })).toEqual([]);
    expect(rules([1], { windSpeed: 19 }).map((r) => r.rule)).toEqual(['High wind']);
    expect(blocks([1], { windSpeed: 19 })).toEqual([]);
    // The same limits as Weather: caution over 8 mph, hold off over 10.
    expect(rules([1], { windSpeed: 5 })).toEqual([]);
    expect(rules([1], { windSpeed: 8 })).toEqual([]);
    expect(rules([1], { windSpeed: 9 }).map((r) => r.rule)).toEqual(['Marginal wind']);
  });

  it('keeps chlorothalonil off stone fruit, and permethrin off apples, while the fruit is on', () => {
    const at = (crop: typeof apples, stage: 'petal_fall' | 'green_fruit') => ({
      crops: [crop],
      cropStages: { 1: [stage] },
    });
    for (const id of [18, 239]) {
      expect(blocks([id], at(peaches, 'green_fruit'))).toEqual(['Fruit on the tree']);
      expect(blocks([id], at(peaches, 'petal_fall'))).toEqual([]);
    }
    expect(blocks([83], at(apples, 'green_fruit'))).toEqual(['Fruit on the tree']);
    expect(blocks([83], at(apples, 'petal_fall'))).toEqual([]);
    expect(blocks([83], at(peaches, 'green_fruit'))).toEqual([]);
    expect(blocks([246], at(apples, 'green_fruit'))).toEqual([]);
  });

  it('never plans a mix the gate forbids, or the dormant oil rate on leaves', () => {
    const plan = (
      stock: number[],
      stage: 'petal_fall' | 'fruit_set' | 'dormant',
      ...crops: (typeof apples)[]
    ) => {
      if (crops.length === 0) crops = [apples];
      const data = {
        crops,
        products: T.products,
        cropGroups: T.crop_groups,
        cropUses: T.crop_uses,
        tankMixRules: T.tank_mix_rules,
        ingredientMap: ingredients,
        sprayEvents: [],
        sprayEventProducts: [],
        sprayEventCrops: [],
        precipHistory: [],
        inventoryProductIds: stock,
        cropStages: Object.fromEntries(crops.map((c) => [c.id, [stage]])),
      };
      const needs = analyzeCropNeeds(
        crops.map((c) => c.id),
        data
      );
      return generateMixPlans(needs, data).flatMap((p) => p.products);
    };
    expect(plan([1, 114], 'fruit_set').map((p) => p.product.id)).toEqual([1]);
    expect(plan([114], 'fruit_set')[0].rateMax).toBe(3);
    expect(plan([114], 'dormant')[0].rateMax).toBe(5);
    expect(plan([1, 18], 'fruit_set', peaches).map((p) => p.product.id)).toEqual([1]);
    expect(plan([18], 'fruit_set', peaches)).toEqual([]);
    expect(plan([18], 'dormant', peaches).map((p) => p.product.id)).toEqual([18]);
    // Immunox is 2/3 fl oz a gallon on apples and 1/2 on peaches: one tank is 1/2.
    const both = plan([1, 3], 'petal_fall', apples, { ...peaches, id: 2 });
    expect(both.find((p) => p.product.id === 3)).toMatchObject({
      rateMin: 0.5,
      suggestedRate: 0.5,
    });
    // A soil drench is not part of a foliar mix.
    expect(plan([240], 'fruit_set')).toEqual([]);
  });
});

import type { UsedSince } from '@/lib/log-spray';
import type {
  Crop,
  Variety,
  VarietyStage,
  Product,
  ActiveIngredient,
  CropGroup,
  CropUse,
  TankMixRule,
  SprayEvent,
  SprayEventProduct,
  SprayEventCrop,
  PhenologicalStage,
} from '@/lib/database.types';
import type { SeasonState } from '@/lib/crop-season-state';
import type { SprayJob } from '@/lib/off-season';
import type { CurrentConditions, HourlyForecast, DailyForecast, SprayRating } from '@/lib/weather';

export interface SprayPlannerProps {
  crops: Crop[];
  varieties: Variety[];
  varietyStages: VarietyStage[];
  products: Product[];
  cropGroups: CropGroup[];
  cropUses: CropUse[];
  tankMixRules: TankMixRule[];
  ingredientMap: Record<number, ActiveIngredient[]>;
  sprayEvents: SprayEvent[];
  sprayEventProducts: SprayEventProduct[];
  sprayEventCrops: SprayEventCrop[];
  precipHistory: Array<{ time: string; precipitation: number }>;
  weatherCurrent: CurrentConditions | null;
  weatherHourly: HourlyForecast[];
  weatherDaily: DailyForecast[];
  sprayWindows: Array<{
    time: string;
    rating: SprayRating;
    temp: number;
    windSpeed: number;
    hoursUntilRain: number | null;
  }>;
  currentRating: SprayRating | null;
  queuedSprays: Array<{
    id: number;
    planned_date: string | null;
    notes: string | null;
    created_at: string;
  }>;
  queuedSprayProducts: Array<{
    id: number;
    queued_spray_id: number;
    product_id: number;
    rate_applied: number | null;
    rate_unit: string;
  }>;
  queuedSprayCrops: Array<{ id: number; queued_spray_id: number; crop_id: number }>;
  inventoryProductIds: number[];
  /** By stock row (`levelNotUpdated`). */
  usedSince: Record<number, UsedSince>;
  inventoryData: Array<{
    id: number;
    product_id: number;
    quantity: number;
    unit: string;
    bottle_unit: string | null;
    bottle_size: number | null;
    cost_dollars: number | null;
  }>;
  /** Crops to pre-select on load (e.g. handed off from the Today dashboard). */
  initialCropIds?: number[];
  /** Each crop's season state (Needs cover, Dormant, Finished ...), by crop id. */
  seasonStates: Record<number, SeasonState>;
  /** Each crop's status word as the Crops list shows it (`cropStatusWord`), by crop id. */
  statusWords: Record<number, string | null>;
  /** Each crop's stages (`cropStages`), by crop id: its group's when it has no varieties. */
  cropStages: Record<number, PhenologicalStage[]>;
  /** The resting crops' sprays that are open or start within a week, each with
   *  when the weather first suits it (`suitableDayText`). */
  seasonSprays: Array<{ job: SprayJob; weather: string | null }>;
}

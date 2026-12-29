'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import type {
  Crop,
  Variety,
  VarietyStage,
  CropGroup,
  PhenologicalStage,
  Product,
  ActiveIngredient,
  Database,
} from '@/lib/database.types';
import type { CoverageInfo } from '@/lib/protection';
import { isPicked, type CropPhi, type UnknownPhi } from '@/lib/phi';
import { harvestPhrase } from '@/lib/harvest-windows';
import { PHENOLOGY_CALENDAR } from '@/lib/phenology';
import { CROP_CATALOG } from '@/lib/crop-catalog';
import { Input } from '@/components/ui/input';
import { PageShell } from '@/components/ui/page-shell';
import { SectionHeader } from '@/components/ui/section-header';
import { Label } from '@/components/ui/label';
import { DialogFooter } from '@/components/ui/dialog';
import { FormDialog, ConfirmDialog } from '@/components/ui/form-dialog';
import { createClient } from '@/lib/db/client';
import {
  Flower2,
  Plus,
  Trash2,
  CalendarDays,
  FlaskConical,
  Shield,
  ChevronDown,
  ChevronLeft,
  ExternalLink,
  Info,
  TriangleAlert,
  Sprout,
  Gauge,
  ShieldCheck,
  Beaker,
  Bug,
  Tag,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import Link from 'next/link';
import {
  STAGES_BY_GROUP,
  DEFAULT_STAGES,
  getStageColor,
  stageGuideText,
  stageForCrop,
} from '@/lib/growth-stages';
import { stageIndex, stageVarColor, stageLabel } from '@/lib/stage-color';
import { CropProblemsPanel } from '@/components/crop-problems-panel';
import { getStageImagePaths } from '@/lib/image-paths';
import { RefImage } from '@/components/ref-image';
import { CropAvatar } from '@/components/crop-glyph';
import { CoverageMeter } from '@/components/coverage-meter';
import { StageTimeline } from '@/components/stage-timeline';
import { covLabel, covColor } from '@/components/status';
import { needsCoverageNow } from '@/lib/coverage-season';
import { calculateDose, rateRange } from '@/lib/dose';
import { useSprayerGallons } from '@/lib/use-sprayer-gallons';
import { productLabel } from '@/lib/product-label';
import { groupsText } from '@/lib/resistance-groups';
import { VARIETY_CATALOG } from '@/lib/variety-catalog';
import { withBase } from '@/lib/base-path';

function formatStage(s: string) {
  return s.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}
/** A pre-harvest date: noon UTC on its calendar day, so it is read in UTC. */
function fmtDate(d: Date | null) {
  return d
    ? d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })
    : '';
}

const stageImageSlugs: Record<string, Record<string, string>> = {
  'Pome Fruit': {
    dormant: 'dormant',
    bud_break: 'silver-tip',
    green_tip: 'green-tip',
    tight_cluster: 'tight-cluster',
    pink: 'pink',
    bloom: 'bloom',
    petal_fall: 'petal-fall',
    fruit_set: 'fruit-set',
    green_fruit: 'green-fruit',
  },
  'Stone Fruit': {
    dormant: 'dormant',
    bud_break: 'bud-swell',
    pink: 'pink',
    bloom: 'bloom',
    petal_fall: 'shuck-split',
    fruit_set: 'fruit-set',
    green_fruit: 'green-fruit',
  },
  Berries: {
    dormant: 'dormant',
    bud_break: 'bud-break',
    bloom: 'bloom',
    fruit_set: 'green-fruit',
    green_fruit: 'fruit-coloring',
  },
  Grapes: {
    dormant: 'dormant',
    bud_break: 'bud-break',
    green_tip: 'shoot-growth',
    bloom: 'bloom',
    fruit_set: 'fruit-set',
    green_fruit: 'veraison',
  },
  Ornamentals: { dormant: 'dormant', bud_break: 'bud-break', bloom: 'bloom' },
};

function slugifyStage(stage: string, groupName?: string): string {
  if (groupName && stageImageSlugs[groupName]?.[stage]) return stageImageSlugs[groupName][stage];
  return stage.replace(/_/g, '-');
}

/** Segmented Monitored / As-needed control for one treatment type. */
function MonitorRow({
  label,
  icon: Icon,
  tracked,
  onChange,
  disabled,
}: {
  label: string;
  icon: LucideIcon;
  tracked: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-xl bg-paper-2 px-3 py-2 ring-1 ring-line">
      <span className="inline-flex items-center gap-2 text-sm font-medium text-ink-2">
        <Icon className="size-3.5 text-ink-3" /> {label}
      </span>
      <div
        className="inline-flex rounded-lg bg-card p-0.5 ring-1 ring-line"
        role="group"
        aria-label={`${label} monitoring mode`}
      >
        <button
          type="button"
          aria-pressed={tracked}
          disabled={disabled}
          onClick={() => onChange(true)}
          className={`rounded-md px-3 py-1 text-xs font-semibold transition-colors ${tracked ? 'bg-leaf text-on-leaf shadow-sm' : 'text-ink-3 hover:text-ink-2'}`}
        >
          Monitored
        </button>
        <button
          type="button"
          aria-pressed={!tracked}
          disabled={disabled}
          onClick={() => onChange(false)}
          className={`rounded-md px-3 py-1 text-xs font-semibold transition-colors ${!tracked ? 'bg-ink text-paper shadow-sm' : 'text-ink-3 hover:text-ink-2'}`}
        >
          As needed
        </button>
      </div>
    </div>
  );
}

/** Meter-slot stand-in shown when a treatment type is set to as-needed (manual). */
function AsNeededMeter({ type }: { type: 'fungicide' | 'insecticide' }) {
  const Icon = type === 'fungicide' ? Beaker : Bug;
  const label = type === 'fungicide' ? 'Fungicide' : 'Insecticide';
  return (
    <div className="cov-meter">
      <div className="cov-top">
        <span className="cov-name">
          <Icon className="size-3.5" /> {label}
        </span>
        <span className="cov-stat" style={{ color: 'var(--ink-3)' }}>
          As needed
        </span>
      </div>
      <div className="cov-track">
        <div className="cov-fill" style={{ width: '100%', background: 'var(--line-2)' }} />
      </div>
      <div className="cov-sub">Manual interventions only — not monitored.</div>
    </div>
  );
}

interface Props {
  crop: Crop;
  cropGroup: CropGroup | null;
  cropGroups: CropGroup[];
  /** The group's calendar stage today, which a crop with no varieties goes by. */
  groupStage?: PhenologicalStage | null;
  varieties: Variety[];
  varietyStages: VarietyStage[];
  fungCoverage: CoverageInfo | null;
  insCoverage: CoverageInfo | null;
  phi: CropPhi;
  /** The newest spray whose interval is not on file: the crop is never "clear" then. */
  phiUnknown: UnknownPhi | null;
  /** Whether the crop's fruit is in season now, for the "Safe to harvest" badge. */
  inSeason: boolean;
  /** The garden is south of the equator (`gardenIsSouth`). */
  south: boolean;
  labeledProducts: Array<{
    product: Product;
    ingredients: ActiveIngredient[];
    rate_min: number | null;
    rate_max: number | null;
    rate_unit: string;
    phi_days: number | null;
    max_apps_per_season: number | null;
    min_interval_days: number | null;
    growth_stage_restrictions: string | null;
    restrictions_text: string | null;
  }>;
  /** Every spray on this crop; `recentSprays` is the last few of them. */
  sprayCount: number;
  recentSprays: Array<{
    id: number;
    date: string;
    notes: string | null;
    products: Array<{
      brand: string;
      rate_applied: number | null;
      rate_unit: string;
      ingredients: Array<{ name: string }>;
    }>;
  }>;
}

export function CropDetailView({
  crop,
  cropGroup,
  cropGroups,
  groupStage = null,
  varieties,
  varietyStages,
  fungCoverage,
  insCoverage,
  phi,
  phiUnknown,
  inSeason,
  south,
  labeledProducts,
  recentSprays,
  sprayCount,
}: Props) {
  const router = useRouter();
  const [sprayerGallons] = useSprayerGallons();
  const [addVarietyOpen, setAddVarietyOpen] = useState(false);
  const [stageEdit, setStageEdit] = useState<{
    varietyId: number;
    varietyName: string;
    current: PhenologicalStage;
  } | null>(null);
  const [deleteConfirm, setDeleteConfirm] = useState<{ id: number; name: string } | null>(null);
  const [deleteCropConfirm, setDeleteCropConfirm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [expandedProduct, setExpandedProduct] = useState<number | null>(null);
  // Monitoring mode per treatment type — optimistic so the toggle flips instantly.
  const [trackFung, setTrackFung] = useState(crop.track_fungicide);
  const [trackIns, setTrackIns] = useState(crop.track_insecticide);

  // The group's stages in this crop's own words (no peach leaf curl on a cherry).
  const stageInfos = (STAGES_BY_GROUP[cropGroup?.name ?? ''] ?? DEFAULT_STAGES).map((info) =>
    stageForCrop(info, crop.name)
  );

  // Index variety stages by variety id (keeping the first row, matching the
  // previous `.find()` semantics) so per-variety lookups below stay O(1).
  const stageByVariety = new Map<number, (typeof varietyStages)[number]>();
  for (const s of varietyStages) {
    if (!stageByVariety.has(s.variety_id)) stageByVariety.set(s.variety_id, s);
  }

  // Representative stage = most advanced across varieties; a crop with none
  // goes by its group's calendar, as on Crops (cropStages).
  const ownStages = varieties.map(
    (v) => (stageByVariety.get(v.id)?.stage ?? 'dormant') as PhenologicalStage
  );
  const stages = ownStages.length === 0 && groupStage ? [groupStage] : ownStages;
  const inBloom = stages.includes('bloom');
  const topStage = stages.length
    ? stages.reduce((a, b) => (stageIndex(b) > stageIndex(a) ? b : a))
    : null;
  const currentIndex = topStage ? stageInfos.findIndex((si) => si.stage === topStage) : -1;

  // Only monitored types drive the protection verdict; as-needed ones are manual.
  const resting = !needsCoverageNow(stages.map((stage) => ({ stage })));
  const protStatuses = resting
    ? []
    : ([
        trackFung ? fungCoverage?.status : undefined,
        trackIns && !inBloom ? insCoverage?.status : undefined,
      ].filter(Boolean) as string[]);
  const worst = protStatuses.includes('red')
    ? 'red'
    : protStatuses.includes('yellow')
      ? 'yellow'
      : protStatuses.length
        ? 'green'
        : 'untracked';
  const bothManual = !trackFung && !trackIns;

  const noHarvestValue = !isPicked(cropGroup?.name);

  // A running interval is shown whatever the season says: a crop's window can
  // be unknown, or early this year, and "Clear" would then be wrong.
  const phiFlag = phi.active && !noHarvestValue;
  const phiCleared = phi.applies && !phi.active && !phiUnknown && inSeason;
  // A crop from the app's list has its group already; one typed by hand, or
  // one the list has no group for, can be given one here.
  const groupIsYours =
    !cropGroup || !CROP_CATALOG.some((e) => e.name === crop.name && e.cropGroup != null);

  /** Say a write failed; true when it did, so its dialog stays open. */
  function notSaved(error: { message: string } | null, doing: string): boolean {
    if (!error) return false;
    setSaving(false);
    window.alert(`Couldn't ${doing}: ${error.message}`);
    return true;
  }
  async function addVariety(formData: FormData) {
    setSaving(true);
    const supabase = createClient();
    const name = formData.get('name') as string;
    const { data, error } = await supabase
      .from('varieties')
      .insert({ name, crop_id: crop.id })
      .select()
      .single();
    if (notSaved(error, `add ${name}`)) return;
    if (data) await supabase.from('variety_stages').insert({ variety_id: data.id });
    setSaving(false);
    setAddVarietyOpen(false);
    router.refresh();
  }
  /** Pin a variety to a stage; null gives it back to the calendar. */
  async function updateStage(varietyId: number, stage: PhenologicalStage | null) {
    setSaving(true);
    const supabase = createClient();
    const existing = stageByVariety.get(varietyId);
    const { error } = existing
      ? await supabase
          .from('variety_stages')
          .update({
            ...(stage && { stage }),
            is_manual_override: stage !== null,
            updated_at: new Date().toISOString(),
          })
          .eq('variety_id', varietyId)
      : await supabase.from('variety_stages').insert({
          variety_id: varietyId,
          ...(stage && { stage }),
          is_manual_override: stage !== null,
        });
    if (notSaved(error, 'set the stage')) return;
    setSaving(false);
    setStageEdit(null);
    router.refresh();
  }
  async function deleteVariety(id: number) {
    setSaving(true);
    const { error } = await createClient().from('varieties').delete().eq('id', id);
    if (notSaved(error, 'delete the variety')) return;
    setSaving(false);
    setDeleteConfirm(null);
    router.refresh();
  }
  async function setGroup(value: string) {
    setSaving(true);
    const { error } = await createClient()
      .from('crops')
      .update({ crop_group_id: value ? Number(value) : null })
      .eq('id', crop.id);
    if (notSaved(error, 'change the group')) return;
    setSaving(false);
    router.refresh();
  }
  async function deleteCrop() {
    setSaving(true);
    const { error } = await createClient().from('crops').delete().eq('id', crop.id);
    if (notSaved(error, `delete ${crop.name}`)) return;
    setSaving(false);
    setDeleteCropConfirm(false);
    router.push('/crops');
    router.refresh();
  }
  async function setMonitoring(
    field: 'track_fungicide' | 'track_insecticide',
    value: boolean,
    setLocal: (v: boolean) => void
  ) {
    setLocal(value); // optimistic
    const patch = { [field]: value } as Database['public']['Tables']['crops']['Update'];
    const { error } = await createClient().from('crops').update(patch).eq('id', crop.id);
    if (error) {
      setLocal(!value);
      window.alert(`Couldn't update monitoring: ${error.message}`);
      return;
    }
    router.refresh();
  }

  return (
    <PageShell
      stagger
      header={
        <>
          <Link href="/crops" className="btn btn-ghost self-start">
            <ChevronLeft className="size-4" /> Crops
          </Link>

          {/* Header */}
          <SectionHeader
            level={1}
            icon={<CropAvatar name={crop.name} group={cropGroup?.name ?? null} size={48} />}
            title={crop.name}
            meta={`${cropGroup?.name ?? 'Uncategorized'} · ${varieties.length} ${
              varieties.length === 1 ? 'variety' : 'varieties'
            }`}
            actions={
              <>
                {topStage && (
                  <span
                    className="badge badge-stage"
                    style={{ ['--stg' as string]: stageVarColor(topStage) }}
                  >
                    <span className="dot" /> {stageLabel(topStage)}
                  </span>
                )}
                {phiCleared && (
                  <span className="badge badge-safe">
                    <ShieldCheck className="size-3" /> Safe to harvest
                  </span>
                )}
                <button
                  onClick={() => setDeleteCropConfirm(true)}
                  className="icon-btn"
                  title="Delete crop"
                >
                  <Trash2 className="size-4" />
                </button>
              </>
            }
          />
        </>
      }
    >
      {/* PHI bar (loud) */}
      {phiFlag && (
        <div className="phi-bar">
          <div className="pb-ico">
            <TriangleAlert className="size-5" />
          </div>
          <div className="txt">
            <strong>Do not harvest.</strong> {phi.product} applied {fmtDate(phi.appliedDate)} —
            pre-harvest interval clears <strong>{fmtDate(phi.endDate)}</strong> ({phi.daysLeft} day
            {phi.daysLeft === 1 ? '' : 's'} away).
          </div>
        </div>
      )}

      {/* Metric trio */}
      <div className="metric-row">
        <div className="metric">
          <div className="m-k">Growth stage</div>
          <div className="m-v" style={{ color: topStage ? stageVarColor(topStage) : 'var(--ink)' }}>
            {topStage ? stageLabel(topStage) : '—'}
          </div>
          <div className="m-sub">
            {noHarvestValue ? 'Ornamental' : `${cropGroup?.name ?? 'Crop'}`}
          </div>
        </div>
        <div className="metric">
          <div className="m-k">Protection</div>
          <div
            className="m-v"
            style={{
              color: bothManual
                ? 'var(--ink-3)'
                : covColor(worst === 'untracked' ? null : (worst as 'red' | 'yellow' | 'green')),
            }}
          >
            {bothManual
              ? 'As needed'
              : resting
                ? 'Resting'
                : worst === 'untracked'
                  ? 'Untracked'
                  : covLabel(worst as 'red' | 'yellow' | 'green')}
          </div>
          <div className="m-sub">
            {resting && !bothManual ? (
              'Dormant or past harvest: no spray cover needed until it leafs out'
            ) : (
              <>
                {!trackFung
                  ? 'Fungicide as needed'
                  : fungCoverage
                    ? `Fungicide ${fungCoverage.status === 'red' ? 'lapsed' : `${fungCoverage.daysRemaining}d`}`
                    : 'Fungicide —'}
                {' · '}
                {!trackIns
                  ? 'Insecticide as needed'
                  : inBloom
                    ? 'Insecticide held'
                    : insCoverage
                      ? `Insecticide ${insCoverage.status === 'red' ? 'lapsed' : `${insCoverage.daysRemaining}d`}`
                      : 'Insecticide —'}
              </>
            )}
          </div>
        </div>
        <div className="metric">
          <div className="m-k">Harvest status</div>
          <div className="m-v" style={{ color: phiFlag ? 'var(--danger)' : 'var(--ink)' }}>
            {noHarvestValue
              ? 'N/A'
              : phiFlag
                ? `Safe ${fmtDate(phi.endDate)}`
                : phiUnknown
                  ? 'Check the label'
                  : 'Clear'}
          </div>
          <div className="m-sub">
            {noHarvestValue
              ? 'Ornamental'
              : phiFlag
                ? `${phi.daysLeft} day${phi.daysLeft === 1 ? '' : 's'} of PHI left`
                : phiUnknown
                  ? ''
                  : 'No active PHI'}
            {!noHarvestValue && phiUnknown && (
              <>
                {phiFlag && '. '}
                No interval on file for {phiUnknown.product}, applied{' '}
                {fmtDate(phiUnknown.appliedDate)}
              </>
            )}
          </div>
        </div>
      </div>

      {groupIsYours && (
        <div className="card panel">
          <SectionHeader
            inCard
            icon={<Tag className="size-4 text-leaf" />}
            title="Crop group"
            meta={cropGroup ? undefined : 'not set'}
          />
          <p className="mb-3 text-xs leading-snug text-ink-3">
            Labels, seasons and pre-harvest intervals are kept per group. Without one the app knows
            none of them for {crop.name}. Choose a group only if this crop belongs to it.
          </p>
          <select
            aria-label="Crop group"
            value={crop.crop_group_id ?? ''}
            disabled={saving}
            onChange={(e) => setGroup(e.target.value)}
            className="h-11 w-full rounded-lg bg-card px-3 text-base ring-1 ring-line sm:w-72"
          >
            <option value="">No group</option>
            {cropGroups.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name}
              </option>
            ))}
          </select>
        </div>
      )}

      {/* Growth timeline */}
      {topStage && (
        <div className="card panel">
          <SectionHeader
            inCard
            icon={<Sprout className="size-4 text-leaf" />}
            title="Growth timeline"
            meta={cropGroup?.name ?? 'stages'}
          />
          <StageTimeline stages={stageInfos} currentIndex={currentIndex} />
          {PHENOLOGY_CALENDAR[cropGroup?.name ?? '']?.some((w) => w.stage === 'bloom') && (
            <p className="mt-3 text-xs leading-snug text-ink-3">
              Stages follow the usual dates for USDA zones 7b–8a in North Carolina
              {south ? ', moved six months' : ''}. If yours blooms earlier or later, set the stage
              on a variety below: insecticides are blocked while any crop is in bloom.
            </p>
          )}
        </div>
      )}

      {/* Protection coverage */}
      <div className="card panel">
        <SectionHeader
          inCard
          icon={<Gauge className="size-4 text-leaf" />}
          title="Protection coverage"
          meta={
            bothManual
              ? 'manual'
              : resting
                ? 'resting'
                : worst === 'untracked'
                  ? 'no spray history'
                  : covLabel(worst as 'red' | 'yellow' | 'green')
          }
        />

        {/* Monitoring mode — track coverage or treat as-needed, per type */}
        <p className="mb-3 text-xs leading-snug text-ink-3">
          <span className="font-semibold text-ink-2">Monitored</span> tracks spray coverage and
          flags this crop on the dashboard when it lapses.{' '}
          <span className="font-semibold text-ink-2">As needed</span> means you treat it manually —
          it&apos;s never shown as due.
        </p>
        <div className="mb-4 grid grid-cols-1 gap-2 sm:grid-cols-2">
          <MonitorRow
            label="Fungicide"
            icon={Beaker}
            tracked={trackFung}
            disabled={saving}
            onChange={(v) => setMonitoring('track_fungicide', v, setTrackFung)}
          />
          <MonitorRow
            label="Insecticide"
            icon={Bug}
            tracked={trackIns}
            disabled={saving}
            onChange={(v) => setMonitoring('track_insecticide', v, setTrackIns)}
          />
        </div>

        <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
          {trackFung ? (
            <CoverageMeter cov={fungCoverage} type="fungicide" resting={resting} />
          ) : (
            <AsNeededMeter type="fungicide" />
          )}
          {trackIns ? (
            <CoverageMeter
              cov={insCoverage}
              type="insecticide"
              suppressed={inBloom}
              resting={resting}
            />
          ) : (
            <AsNeededMeter type="insecticide" />
          )}
        </div>
      </div>

      {/* Harvest value */}
      {!noHarvestValue && (
        <HarvestValueEditor
          cropId={crop.id}
          pricePerLb={crop.price_market_per_lb}
          avgLbPerCount={crop.avg_lb_per_count}
        />
      )}

      {/* Treatment history + Varieties */}
      <div className={`detail-grid${varieties.length === 0 ? ' is-single' : ''}`}>
        <div className="card panel">
          <SectionHeader
            inCard
            icon={<FlaskConical className="size-4 text-warn" />}
            title="Treatment history"
            meta={
              sprayCount > recentSprays.length
                ? `Last ${recentSprays.length} of ${sprayCount} applications`
                : `${sprayCount} application${sprayCount === 1 ? '' : 's'}`
            }
          />
          {recentSprays.length ? (
            <div className="spray-list">
              {recentSprays.map((spray) => (
                <Link
                  key={spray.id}
                  href={`/history#spray-${spray.id}`}
                  className="spray-item !no-underline"
                >
                  <div className="si-rail">
                    <div
                      className="si-icon"
                      style={{
                        background: 'color-mix(in srgb, var(--leaf) 14%, var(--card))',
                        color: 'var(--leaf)',
                      }}
                    >
                      <CalendarDays className="size-4" />
                    </div>
                  </div>
                  <div className="si-body">
                    <div className="si-top">
                      <span className="si-name">
                        {spray.products
                          .map((p) => productLabel(p.brand, p.ingredients))
                          .join(' + ') || 'Spray'}
                      </span>
                      <span className="si-date">
                        {new Date(spray.date + 'T12:00:00').toLocaleDateString('en-US', {
                          month: 'short',
                          day: 'numeric',
                        })}
                      </span>
                    </div>
                    {spray.products.some((p) => p.rate_applied != null) && (
                      <div className="si-facts">
                        {spray.products
                          .filter((p) => p.rate_applied != null)
                          .map((p, i) => (
                            <span key={i}>
                              {p.brand} {p.rate_applied} {p.rate_unit}
                            </span>
                          ))}
                      </div>
                    )}
                    {spray.notes && (
                      <div className="mt-2 flex gap-2 text-xs text-ink-2">
                        <Info className="mt-0.5 size-3.5 shrink-0 text-ink-3" /> {spray.notes}
                      </div>
                    )}
                  </div>
                  <ExternalLink className="size-3.5 shrink-0 self-center text-ink-3" />
                </Link>
              ))}
            </div>
          ) : (
            <div className="py-5 text-center text-sm text-ink-3">
              No treatments logged for {crop.name}.
            </div>
          )}
        </div>

        {varieties.length > 0 && (
          <div className="card panel">
            <SectionHeader
              inCard
              icon={<Sprout className="size-4 text-leaf" />}
              title="Varieties"
              actions={
                <button
                  onClick={() => setAddVarietyOpen(true)}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-leaf hover:text-leaf-dk"
                >
                  <Plus className="size-3" /> Add
                </button>
              }
            />
            <div className="space-y-2">
              {varieties.map((v) => {
                const vs = stageByVariety.get(v.id);
                const stage = vs?.stage ?? 'dormant';
                const isBloom = stage === 'bloom';
                const sc = getStageColor(stage);
                const profile = VARIETY_CATALOG[v.name];
                const imgSlug = v.name
                  .toLowerCase()
                  .replace(/[^a-z0-9]+/g, '-')
                  .replace(/^-|-$/g, '');
                const imgPaths = [
                  withBase(`/images/varieties/${imgSlug}.jpg`),
                  withBase(`/images/varieties/${imgSlug}.png`),
                  withBase(`/images/varieties/${imgSlug}.webp`),
                ];
                return (
                  <details
                    key={v.id}
                    className="group/variety overflow-hidden rounded-lg bg-card ring-1 ring-border/60"
                  >
                    <summary className="flex cursor-pointer list-none select-none items-center gap-3 px-3 py-2 transition-colors hover:bg-muted/40 [&::-webkit-details-marker]:hidden">
                      <RefImage
                        paths={imgPaths}
                        alt={v.name}
                        className="size-10 shrink-0 rounded-lg ring-1 ring-black/[0.06]"
                        fallback={
                          <CropAvatar name={crop.name} group={cropGroup?.name ?? null} size={40} />
                        }
                      />
                      <div className="min-w-0 flex-1">
                        <span className="block truncate text-xs font-medium">{v.name}</span>
                        {profile && (
                          <span className="block truncate text-xs text-muted-foreground">
                            {harvestPhrase(profile.harvestWindow, south)}
                          </span>
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.preventDefault();
                          setStageEdit({ varietyId: v.id, varietyName: v.name, current: stage });
                        }}
                        className="shrink-0"
                      >
                        <span
                          className={`inline-flex items-center gap-0.5 rounded-full px-2 py-0.5 text-xs font-semibold ring-1 transition-all hover:ring-2 ${sc.bg} ${sc.text} ${sc.ring}`}
                        >
                          {isBloom && <Flower2 className="size-2.5" />}
                          {formatStage(stage)}
                        </span>
                      </button>
                      <ChevronDown className="size-3.5 shrink-0 text-muted-foreground transition-transform group-open/variety:rotate-180" />
                    </summary>
                    <div className="space-y-3 border-t border-border/40 px-3 pb-3">
                      {profile ? (
                        <div className="space-y-3 pt-3 text-xs leading-snug">
                          <p className="text-foreground/80">{profile.description}</p>
                          <div>
                            <p className="mb-0.5 text-xs font-medium uppercase tracking-[0.14em] text-muted-foreground">
                              Flavor
                            </p>
                            <p className="text-foreground/80">{profile.taste}</p>
                          </div>
                          <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
                            <div>
                              <p className="text-xs font-medium uppercase tracking-[0.14em] text-muted-foreground">
                                Harvest
                              </p>
                              <p className="text-foreground/80">
                                {harvestPhrase(profile.harvestWindow, south)}
                              </p>
                            </div>
                            {profile.chillHours && (
                              <div>
                                <p className="text-xs font-medium uppercase tracking-[0.14em] text-muted-foreground">
                                  Chill hrs
                                </p>
                                <p className="text-foreground/80">{profile.chillHours}</p>
                              </div>
                            )}
                            {profile.diseaseNotes && (
                              <div className="col-span-2">
                                <p className="text-xs font-medium uppercase tracking-[0.14em] text-muted-foreground">
                                  Disease notes
                                </p>
                                <p className="leading-snug text-foreground/80">
                                  {profile.diseaseNotes}
                                </p>
                              </div>
                            )}
                          </div>
                          {profile.features.length > 0 && (
                            <div>
                              <p className="mb-1 text-xs font-medium uppercase tracking-[0.14em] text-muted-foreground">
                                Key features
                              </p>
                              <ul className="space-y-0.5 text-xs leading-snug text-foreground/75">
                                {profile.features.map((f, i) => (
                                  <li key={i} className="flex gap-2">
                                    <span className="shrink-0 text-leaf/60">•</span>
                                    <span>{f}</span>
                                  </li>
                                ))}
                              </ul>
                            </div>
                          )}
                        </div>
                      ) : (
                        <p className="pt-3 text-xs italic text-muted-foreground">
                          No catalog profile for this variety yet.
                        </p>
                      )}
                      <div className="flex justify-end pt-1">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.preventDefault();
                            setDeleteConfirm({ id: v.id, name: v.name });
                          }}
                          className="inline-flex items-center gap-1 text-xs text-muted-foreground transition-colors hover:text-destructive"
                        >
                          <Trash2 className="size-3" /> Remove variety
                        </button>
                      </div>
                    </div>
                  </details>
                );
              })}
            </div>
          </div>
        )}
      </div>

      {/* Add variety inline (when none) */}
      {varieties.length === 0 && (
        <div className="text-center">
          <button onClick={() => setAddVarietyOpen(true)} className="btn">
            <Plus className="size-4" /> Add a variety
          </button>
        </div>
      )}

      {/* Problems & disease reference */}
      <CropProblemsPanel
        cropId={crop.id}
        cropGroupName={cropGroup?.name ?? null}
        ingredients={labeledProducts.flatMap((lp) => lp.ingredients)}
      />

      {/* Labeled products */}
      {labeledProducts.length > 0 && (
        <details className="info-banner">
          <summary>
            <FlaskConical className="size-4 !text-leaf" />
            <b>Labeled products</b>
            <span className="ib-hint">
              {labeledProducts.length} for {cropGroup?.name ?? 'this crop'}
            </span>
          </summary>
          <div className="ib-body space-y-2">
            {labeledProducts.map((lp, i) => {
              const isExpanded = expandedProduct === i;
              const dose = lp.rate_max
                ? calculateDose(lp.rate_max, lp.rate_unit, sprayerGallons)
                : null;
              const ingType = lp.ingredients[0]?.type;
              return (
                <div key={i} className="overflow-hidden rounded-lg bg-card ring-1 ring-border/60">
                  <button
                    onClick={() => setExpandedProduct(isExpanded ? null : i)}
                    className="flex w-full items-center gap-3 px-3 py-2 text-left transition-colors hover:bg-muted/40"
                  >
                    <div className="grid size-6 shrink-0 place-items-center rounded-md bg-paper-2">
                      <FlaskConical className="size-3 text-ink-2" />
                    </div>
                    <span className="min-w-0 flex-1 truncate text-xs font-medium">
                      {productLabel(lp.product.brand, lp.ingredients)}
                    </span>
                    <span className="grp-badge capitalize">{ingType}</span>
                    <ChevronDown
                      className={`size-3 text-muted-foreground transition-transform ${isExpanded ? 'rotate-180' : ''}`}
                    />
                  </button>
                  {isExpanded && (
                    <div className="space-y-2 px-3 pb-3 text-xs leading-relaxed">
                      <div>
                        <p className="mb-0.5 font-semibold text-foreground/80">
                          Active ingredients
                        </p>
                        <p className="text-muted-foreground">
                          {lp.ingredients.map((ing) => ing.name).join(', ')}
                          {groupsText(lp.ingredients) && (
                            <span className="text-muted-foreground">
                              {' '}
                              · {groupsText(lp.ingredients)}
                            </span>
                          )}
                        </p>
                      </div>
                      <div className="flex gap-4">
                        <div className="flex-1">
                          <p className="mb-0.5 font-semibold text-foreground/80">
                            Application rate
                          </p>
                          <p className="text-muted-foreground">
                            {rateRange(lp.rate_min, lp.rate_max)} {lp.rate_unit}
                            {dose && (
                              <span className="text-leaf">
                                {' '}
                                ({dose.bestDisplay} / {sprayerGallons} gal)
                              </span>
                            )}
                          </p>
                        </div>
                        {lp.phi_days != null && (
                          <div>
                            <p className="mb-0.5 font-semibold text-foreground/80">PHI</p>
                            <p className="text-muted-foreground">{lp.phi_days} days</p>
                          </div>
                        )}
                      </div>
                      {lp.restrictions_text && (
                        <div className="rounded-lg bg-paper-2 px-3 py-2 ring-1 ring-border/60">
                          <p className="mb-0.5 font-semibold text-foreground/80">Restrictions</p>
                          <p className="text-muted-foreground">{lp.restrictions_text}</p>
                        </div>
                      )}
                      <Link
                        href={`/products/${lp.product.id}`}
                        className="inline-flex items-center gap-1 text-xs font-medium text-leaf hover:text-leaf-dk"
                      >
                        View full product details <Shield className="size-2.5" />
                      </Link>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </details>
      )}

      {/* Dialogs */}
      <FormDialog open={addVarietyOpen} onOpenChange={setAddVarietyOpen} title="Add Variety">
        <form action={addVariety} className="mt-1 space-y-4">
          <div className="space-y-2">
            <Label htmlFor="var-name" className="text-xs font-medium text-muted-foreground">
              Name
            </Label>
            <Input
              id="var-name"
              name="name"
              required
              placeholder="e.g., Honeycrisp"
              className="rounded-lg"
            />
          </div>
          <DialogFooter>
            <button
              type="button"
              onClick={() => setAddVarietyOpen(false)}
              className="rounded-lg px-4 py-2 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground shadow-sm transition-colors hover:opacity-90 disabled:opacity-50"
            >
              {saving ? 'Saving...' : 'Add Variety'}
            </button>
          </DialogFooter>
        </form>
      </FormDialog>

      <FormDialog
        open={stageEdit !== null}
        onOpenChange={() => setStageEdit(null)}
        title="Set Growth Stage"
        className="sm:max-w-md"
      >
        <div className="mt-1 max-h-[60vh] space-y-2 overflow-y-auto pb-2 pr-1">
          {stageEdit && stageByVariety.get(stageEdit.varietyId)?.is_manual_override && (
            <button
              type="button"
              onClick={() => updateStage(stageEdit.varietyId, null)}
              disabled={saving}
              className="w-full rounded-xl bg-card px-3 py-3 text-left ring-1 ring-border/60 transition-all hover:bg-muted/50"
            >
              <span className="block text-sm font-semibold">Follow the calendar</span>
              <span className="block text-xs text-muted-foreground">
                {formatStage(stageEdit.current)} was set by hand on{' '}
                {new Date(stageByVariety.get(stageEdit.varietyId)!.updated_at).toLocaleDateString(
                  'en-US',
                  { month: 'short', day: 'numeric' }
                )}
                , and holds until its season is over.
              </span>
            </button>
          )}
          {stageInfos.map((info) => {
            const s = info.stage;
            const isCurrent = stageEdit?.current === s;
            const isBloom = s === 'bloom';
            return (
              <button
                key={s}
                onClick={() => stageEdit && updateStage(stageEdit.varietyId, s)}
                disabled={saving}
                className={`w-full rounded-xl px-3 py-3 text-left transition-all ${isCurrent ? (isBloom ? 'bg-bloom-bg ring-2 ring-bloom shadow-sm' : 'bg-leaf-tint ring-2 ring-leaf shadow-sm') : 'bg-card ring-1 ring-border/60 hover:bg-muted/50'}`}
              >
                <div className="flex items-start gap-3">
                  <RefImage
                    paths={getStageImagePaths(
                      cropGroup?.name ?? '',
                      slugifyStage(info.stage, cropGroup?.name ?? '')
                    )}
                    alt={`${crop.name} — ${info.label}`}
                    description={stageGuideText(stageInfos, info)}
                    className="size-14 shrink-0 rounded-lg ring-1 ring-black/[0.06]"
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold">{info.label}</span>
                      {isCurrent && (
                        <span className="rounded-full bg-leaf-lt px-2 py-0 text-xs font-semibold text-leaf-dk">
                          Current
                        </span>
                      )}
                      {isBloom && !isCurrent && <Flower2 className="size-3 text-bloom" />}
                    </div>
                    {info.description && (
                      <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">
                        {stageGuideText(stageInfos, info)}
                      </p>
                    )}
                  </div>
                </div>
              </button>
            );
          })}
        </div>
      </FormDialog>

      <ConfirmDialog
        open={deleteConfirm !== null}
        onOpenChange={() => setDeleteConfirm(null)}
        title={`Delete ${deleteConfirm?.name}?`}
        description="This variety will be permanently removed."
        onConfirm={() => deleteConfirm && deleteVariety(deleteConfirm.id)}
        loading={saving}
      />
      <ConfirmDialog
        open={deleteCropConfirm}
        onOpenChange={setDeleteCropConfirm}
        title={`Delete ${crop.name}?`}
        description={`This will permanently delete ${crop.name} and all its varieties. This cannot be undone.`}
        confirmLabel="Delete Crop"
        onConfirm={deleteCrop}
        loading={saving}
      />
    </PageShell>
  );
}

const WEIGHT_UNITS = ['lb', 'oz', 'kg', 'g'] as const;

function toLbDetail(weight: number, unit: string): number {
  switch (unit) {
    case 'oz':
      return weight / 16;
    case 'kg':
      return weight * 2.20462;
    case 'g':
      return weight / 453.592;
    default:
      return weight;
  }
}

function HarvestValueEditor({
  cropId,
  pricePerLb,
  avgLbPerCount,
}: {
  cropId: number;
  pricePerLb: number | null;
  avgLbPerCount: number | null;
}) {
  const router = useRouter();
  async function save(patch: {
    price_market_per_lb?: number | null;
    avg_lb_per_count?: number | null;
  }) {
    const { error } = await createClient().from('crops').update(patch).eq('id', cropId);
    if (error) window.alert(`Couldn't save the harvest value: ${error.message}`);
    router.refresh();
  }
  return (
    <section className="card panel space-y-3">
      <SectionHeader icon={<Info className="size-4 text-ink-3" />} title="Harvest value" />
      <MoneyPerLbField value={pricePerLb} onSave={(v) => save({ price_market_per_lb: v })} />
      <ContainerCalc onApply={(perLb) => save({ price_market_per_lb: perLb })} />
      <WeightEachField value={avgLbPerCount} onSave={(v) => save({ avg_lb_per_count: v })} />
    </section>
  );
}

function MoneyPerLbField({
  value,
  onSave,
}: {
  value: number | null;
  onSave: (v: number | null) => void;
}) {
  const [local, setLocal] = useState(value?.toString() ?? '');
  const [prev, setPrev] = useState(value);
  if (value !== prev) {
    setPrev(value);
    setLocal(value?.toString() ?? '');
  }
  function commit() {
    const n = parseFloat(local);
    const next = isNaN(n) || n < 0 ? null : n;
    if (next !== value) onSave(next);
  }
  return (
    <label className="block">
      <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
        Price per pound
      </span>
      <span className="mt-1 flex items-center gap-1 rounded-lg bg-card px-3 py-2 ring-1 ring-border/60 focus-within:ring-2 focus-within:ring-ring/50">
        <span className="text-sm text-muted-foreground">$</span>
        <input
          type="text"
          inputMode="decimal"
          placeholder="—"
          value={local}
          onChange={(e) => setLocal(e.target.value)}
          onBlur={commit}
          onKeyDown={(e) => {
            if (e.key === 'Enter') e.currentTarget.blur();
          }}
          className="min-w-0 flex-1 bg-transparent text-sm tabular-nums focus:outline-none"
        />
        <span className="text-xs text-muted-foreground">/ lb</span>
      </span>
    </label>
  );
}

function ContainerCalc({ onApply }: { onApply: (perLb: number) => void }) {
  const [qty, setQty] = useState('');
  const [unit, setUnit] = useState('oz');
  const [price, setPrice] = useState('');
  const q = parseFloat(qty);
  const p = parseFloat(price);
  const lb = !isNaN(q) && q > 0 ? toLbDetail(q, unit) : null;
  const perLb = lb != null && !isNaN(p) && p >= 0 ? p / lb : null;
  return (
    <div className="space-y-2 rounded-lg bg-muted/40 p-3 ring-1 ring-border/50">
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
        Set from a store price
      </p>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <input
          inputMode="decimal"
          value={qty}
          onChange={(e) => setQty(e.target.value)}
          placeholder="16"
          className="h-8 w-12 rounded-md bg-card px-2 text-right tabular-nums ring-1 ring-border/60 focus:outline-none focus:ring-2 focus:ring-ring/50"
        />
        <select
          value={unit}
          onChange={(e) => setUnit(e.target.value)}
          className="h-8 rounded-md bg-card px-1 text-xs ring-1 ring-border/60 focus:outline-none"
        >
          {WEIGHT_UNITS.map((u) => (
            <option key={u} value={u}>
              {u}
            </option>
          ))}
        </select>
        <span className="text-muted-foreground">for</span>
        <span className="flex h-8 items-center rounded-md bg-card px-2 ring-1 ring-border/60 focus-within:ring-2 focus-within:ring-ring/50">
          <span className="text-xs text-muted-foreground">$</span>
          <input
            inputMode="decimal"
            value={price}
            onChange={(e) => setPrice(e.target.value)}
            placeholder="3.98"
            className="w-14 bg-transparent text-sm tabular-nums focus:outline-none"
          />
        </span>
      </div>
      <div className="flex items-center justify-between">
        <span className="text-xs tabular-nums text-muted-foreground">
          {perLb != null ? `= $${perLb.toFixed(2)} / lb` : 'enter weight + price'}
        </span>
        <button
          type="button"
          disabled={perLb == null}
          onClick={() => {
            if (perLb != null) onApply(Number(perLb.toFixed(4)));
          }}
          className="text-xs font-medium text-leaf hover:text-leaf-dk disabled:cursor-not-allowed disabled:opacity-40"
        >
          Use this
        </button>
      </div>
    </div>
  );
}

function WeightEachField({
  value,
  onSave,
}: {
  value: number | null;
  onSave: (v: number | null) => void;
}) {
  const [local, setLocal] = useState(value?.toString() ?? '');
  const [unit, setUnit] = useState('lb');
  const [prev, setPrev] = useState(value);
  if (value !== prev) {
    setPrev(value);
    setLocal(value?.toString() ?? '');
    setUnit('lb');
  }
  function commit() {
    const n = parseFloat(local);
    if (isNaN(n) || n <= 0) {
      if (value != null) onSave(null);
      else setLocal('');
      return;
    }
    const lb = Number(toLbDetail(n, unit).toFixed(4));
    if (lb !== value) onSave(lb);
  }
  return (
    <label className="block">
      <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
        Avg weight each
      </span>
      <span className="mt-1 flex items-center gap-2">
        <span className="flex flex-1 items-center rounded-lg bg-card px-3 py-2 ring-1 ring-border/60 focus-within:ring-2 focus-within:ring-ring/50">
          <input
            type="text"
            inputMode="decimal"
            placeholder="—"
            value={local}
            onChange={(e) => setLocal(e.target.value)}
            onBlur={commit}
            onKeyDown={(e) => {
              if (e.key === 'Enter') e.currentTarget.blur();
            }}
            className="min-w-0 flex-1 bg-transparent text-sm tabular-nums focus:outline-none"
          />
        </span>
        <select
          value={unit}
          onChange={(e) => setUnit(e.target.value)}
          className="h-10 rounded-lg bg-card px-2 text-xs ring-1 ring-border/60 focus:outline-none"
        >
          {WEIGHT_UNITS.map((u) => (
            <option key={u} value={u}>
              {u}
            </option>
          ))}
        </select>
      </span>
      <span className="mt-1 block text-xs text-muted-foreground">
        Used to value picks logged by the count (e.g. &ldquo;3 ct&rdquo;).
      </span>
    </label>
  );
}

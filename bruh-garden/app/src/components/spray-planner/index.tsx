'use client';

import { useState, useMemo, useEffect, useRef } from 'react';
import { useRouter } from 'next/navigation';
import { useToast } from '@/components/ui/toast';
import { createClient } from '@/lib/db/client';
import {
  analyzeCropNeeds,
  generateMixPlans,
  getAlternatives,
  labelRate,
  type MixPlan,
  type MixProduct,
} from '@/lib/mix-planner';
import { evaluateInterlocks } from '@/lib/interlocks';
import { calculateDose } from '@/lib/dose';
import { doseCost } from '@/lib/spray-cost';
import { useSprayerGallons } from '@/lib/use-sprayer-gallons';
import { productLabel } from '@/lib/product-label';
import { cropPillStyle, colorsForCrop } from '@/lib/crop-colors';
import { cropsByCategory } from '@/lib/crop-category';
import { SEASON_LABEL } from '@/lib/crop-season-state';
import { AREA_STYLE } from '@/lib/area-meta';
import { stampAfter, usedDay, type UsedSince } from '@/lib/log-spray';
import { groupsText, resistanceGroups } from '@/lib/resistance-groups';
import { SeasonJobText } from '@/components/season-job-text';
import { SprayWindowTimeline } from '@/components/spray-window-timeline';
import { highAhead, hoursUntilRain } from '@/lib/weather';
import { COVERAGE_DEFAULTS } from '@/config/thresholds';
import { urgencyConfig, roleDot } from '@/lib/theme';
import { useStockQuestion } from '@/components/not-in-stock';
import { useSprayMutations } from './use-spray-mutations';
import { BlockLines, QueuedEditPanel } from './queued-edit-panel';
import { SprayTimingPanel } from './spray-timing-panel';
import type { SprayPlannerProps } from './types';
import {
  Shield,
  AlertTriangle,
  Flower2,
  ChevronDown,
  Check,
  ArrowRight,
  X,
  CloudRain,
  Crosshair,
  Trash2,
} from 'lucide-react';
import { withBase } from '@/lib/base-path';
import { SectionHeader } from '@/components/ui/section-header';

export type { SprayPlannerProps } from './types';

export function SprayPlanner(props: SprayPlannerProps) {
  const [sprayerGallons] = useSprayerGallons();
  const { ask, dialog: stockQuestion } = useStockQuestion({
    products: props.products,
    stockedIds: props.inventoryData.map((i) => i.product_id),
    ingredients: props.ingredientMap,
  });
  const { logging, queueSpray, logMix, saveQueuedEdit, removeQueuedSpray, logQueuedSpray } =
    useSprayMutations(sprayerGallons, ask);

  // ── State ──
  const [selectedCropIds, setSelectedCropIds] = useState<number[]>(props.initialCropIds ?? []);
  const [overrides, setOverrides] = useState<Map<string, number>>(new Map());
  const [swapping, setSwapping] = useState<{
    planId: string;
    mixProduct: MixProduct;
    groupIds: number[];
  } | null>(null);
  const [rates, setRates] = useState<Record<string, number>>({});
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [loggedMixes, setLoggedMixes] = useState<string[]>([]);
  const [expandedMix, setExpandedMix] = useState<string | null>(null);
  const [dismissedMixes, setDismissedMixes] = useState<string[]>([]);
  const [removedProducts, setRemovedProducts] = useState<string[]>([]);
  const [queuedMixId, setQueuedMixId] = useState<string | null>(null);
  const [editingQueued, setEditingQueued] = useState<number | null>(null);
  const [inventoryEditProductId, setInventoryEditProductId] = useState<number | null>(null);
  const [planAhead, setPlanAhead] = useState(false);
  const [editProducts, setEditProducts] = useState<number[]>([]);
  const [editRates, setEditRates] = useState<Record<number, number>>({});
  const [editUnits, setEditUnits] = useState<Record<number, string>>({});
  const [editNotes, setEditNotes] = useState('');
  const [groupInfo, setGroupInfo] = useState<{
    scheme: 'FRAC' | 'IRAC';
    group: string;
    productBrand: string;
    modeOfAction: string | null;
  } | null>(null);

  // ── Memoized data ──
  const ingMap = useMemo(
    () => new Map(Object.entries(props.ingredientMap).map(([k, v]) => [Number(k), v])),
    [props.ingredientMap]
  );

  const plannerData = useMemo(
    () => ({
      crops: props.crops,
      products: props.products,
      cropGroups: props.cropGroups,
      cropUses: props.cropUses,
      tankMixRules: props.tankMixRules,
      ingredientMap: ingMap,
      sprayEvents: props.sprayEvents,
      sprayEventProducts: props.sprayEventProducts,
      sprayEventCrops: props.sprayEventCrops,
      precipHistory: props.precipHistory,
      inventoryProductIds: planAhead ? undefined : props.inventoryProductIds,
      cropStages: props.cropStages,
    }),
    [props, ingMap, planAhead]
  );

  // ── Derived data ──
  const cropNeeds = useMemo(
    () => (selectedCropIds.length > 0 ? analyzeCropNeeds(selectedCropIds, plannerData) : []),
    [selectedCropIds, plannerData]
  );

  const mixPlans = useMemo(() => {
    if (cropNeeds.length === 0) return [];
    const needs = planAhead ? cropNeeds.map((cn) => ({ ...cn, needsFungicide: true })) : cropNeeds;
    return generateMixPlans(needs, plannerData, overrides);
  }, [cropNeeds, plannerData, overrides, planAhead]);

  const needCoverCount = props.crops.filter((c) => props.seasonStates[c.id] === 'needs').length;
  const restingCount = props.crops.filter((c) => {
    const st = props.seasonStates[c.id];
    return st === 'dormant' || st === 'finished';
  }).length;

  const effectiveExpanded = expandedMix ?? mixPlans[0]?.id ?? null;
  const showMixes = selectedCropIds.length > 0;

  // When crops are handed off from the Today dashboard, scroll the
  // recommendations into view so the user lands on the actionable part
  // rather than re-confirming the crop picker.
  const mixSectionRef = useRef<HTMLDivElement | null>(null);
  const didHandoffScroll = useRef(false);
  useEffect(() => {
    if (didHandoffScroll.current) return;
    if ((props.initialCropIds?.length ?? 0) === 0 || mixPlans.length === 0) return;
    didHandoffScroll.current = true;
    mixSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [props.initialCropIds, mixPlans.length]);

  // ── Handlers ──
  function toggleCrop(id: number) {
    setSelectedCropIds((prev) =>
      prev.includes(id) ? prev.filter((c) => c !== id) : [...prev, id]
    );
    setOverrides(new Map());
    setLoggedMixes([]);
    setDismissedMixes([]);
    setRemovedProducts([]);
    setPlanAhead(false);
  }

  function selectAll() {
    setSelectedCropIds(props.crops.map((c) => c.id));
    setOverrides(new Map());
  }

  function substituteProduct(groupIds: number[], role: MixProduct['role'], newProductId: number) {
    const next = new Map(overrides);
    for (const gid of groupIds) {
      next.set(`${gid}-${role}`, newProductId);
    }
    setOverrides(next);
    setSwapping(null);
  }

  async function handleQueueSpray(plan: MixPlan) {
    const id = await queueSpray(plan, rates, notes);
    if (id != null) setQueuedMixId(plan.id);
  }

  async function handleLogMix(plan: MixPlan, volumeGallons?: number) {
    if (!(await logMix(plan, rates, notes, volumeGallons))) return;
    setLoggedMixes((prev) => [...prev, plan.id]);
    setQueuedMixId(null);
  }

  function getInterlocks(productIds: number[], cropIds: number[]) {
    return evaluateInterlocks({
      selectedProducts: props.products.filter((p) => productIds.includes(p.id)),
      selectedCropIds: cropIds,
      crops: props.crops,
      cropGroups: props.cropGroups,
      varieties: props.varieties,
      varietyStages: props.varietyStages,
      productIngredientMap: ingMap,
      tankMixRules: props.tankMixRules,
      cropUses: props.cropUses,
      cropStages: props.cropStages,
      sprayEvents: props.sprayEvents,
      sprayEventProducts: props.sprayEventProducts,
      sprayEventCrops: props.sprayEventCrops,
      allProducts: props.products,
      currentTemp: props.weatherCurrent?.temp ?? null,
      forecastHighTemp: highAhead(props.weatherHourly) ?? props.weatherDaily[0]?.tempHigh ?? null,
      windSpeed: props.weatherCurrent?.windSpeed ?? null,
      hoursUntilRain: hoursUntilRain(props.weatherHourly),
      now: new Date(),
    });
  }

  const blocksOf = (productIds: number[], cropIds: number[]) =>
    getInterlocks(productIds, cropIds).filter((i) => i.severity === 'block');

  // ── Queued spray cards ──
  const queuedSprayCards = props.queuedSprays.map((qs) => {
    const qProds = props.queuedSprayProducts
      .filter((qp) => qp.queued_spray_id === qs.id)
      .map((qp) => ({ ...qp, product: props.products.find((p) => p.id === qp.product_id) }))
      .filter((qp) => qp.product);
    const qCrops = props.queuedSprayCrops
      .filter((qc) => qc.queued_spray_id === qs.id)
      .map((qc) => ({ ...qc, crop: props.crops.find((c) => c.id === qc.crop_id) }))
      .filter((qc) => qc.crop);
    return { ...qs, products: qProds, crops: qCrops };
  });

  function startEditQueued(qs: (typeof queuedSprayCards)[0]) {
    setEditingQueued(qs.id);
    setEditProducts(qs.products.map((p) => p.product_id));
    setEditRates(
      Object.fromEntries(
        qs.products.filter((p) => p.rate_applied).map((p) => [p.product_id, p.rate_applied!])
      )
    );
    setEditUnits(Object.fromEntries(qs.products.map((p) => [p.product_id, p.rate_unit])));
    setEditNotes(qs.notes || '');
    setExpandedMix(`queued-${qs.id}`);
  }

  /** A product's label maximum on a queued spray's crops, and which of them it is not labelled for. */
  function labelFor(qs: (typeof queuedSprayCards)[0], productId: number) {
    const crops = qs.crops.map((qc) => qc.crop!);
    const inLeaf = crops.some((c) => props.cropStages[c.id]?.some((s) => s !== 'dormant'));
    return {
      max: labelRate(
        props.cropUses,
        productId,
        crops.map((c) => c.crop_group_id),
        inLeaf
      ),
      offLabel: crops
        .filter(
          (c) =>
            !props.cropUses.some(
              (u) => u.product_id === productId && u.crop_group_id === c.crop_group_id
            )
        )
        .map((c) => c.name),
    };
  }

  function toggleEditProduct(qs: (typeof queuedSprayCards)[0], productId: number) {
    if (editProducts.includes(productId)) {
      setEditProducts(editProducts.filter((p) => p !== productId));
      return;
    }
    setEditProducts([...editProducts, productId]);
    const { max } = labelFor(qs, productId);
    if (editUnits[productId] === undefined && max) {
      setEditUnits({ ...editUnits, [productId]: max.unit });
      if (max.rate != null) setEditRates({ ...editRates, [productId]: max.rate });
    }
  }

  // ── Render ──
  return (
    <div className="space-y-6">
      {stockQuestion}
      {/* ── Queued Sprays ── */}
      {queuedSprayCards.length > 0 && (
        <section>
          <SectionHeader as="h2" title="Queued Sprays" />
          <div className="space-y-2">
            {queuedSprayCards.map((qs) => {
              const isExpQ = expandedMix === `queued-${qs.id}`;
              const maxRainFast = Math.max(
                ...qs.products.map(
                  (p) => p.product?.rain_fastness_hours ?? COVERAGE_DEFAULTS.rainFastnessHours
                )
              );
              const hUntilRain = hoursUntilRain(props.weatherHourly);
              const rainOk = hUntilRain === null || hUntilRain >= maxRainFast;

              const coverages = qs.products
                .filter((p) => p.product?.cover_spray_interval_days)
                .map((p) => ({
                  brand: p.product!.brand,
                  days: p.product!.cover_spray_interval_days!,
                }));

              return (
                <div
                  key={qs.id}
                  className="rounded-xl bg-leaf-tint ring-1 ring-leaf-lt shadow-sm overflow-hidden"
                >
                  <button
                    onClick={() => setExpandedMix(isExpQ ? null : `queued-${qs.id}`)}
                    className="w-full flex items-center gap-3 px-4 py-3 text-left hover:bg-emerald-50/40 transition-colors"
                  >
                    <div className="flex items-center justify-center w-8 h-8 rounded-lg bg-emerald-100 ring-1 ring-emerald-200/50 shrink-0">
                      <Crosshair className="w-3.5 h-3.5 text-emerald-700" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-xs font-semibold text-leaf-dk">
                        {qs.crops.map((qc) => qc.crop!.name).join(', ')}
                      </p>
                      <p className="text-xs text-ink-3 truncate">
                        {qs.products.map((qp) => qp.product!.brand).join(' + ')}
                      </p>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      {!rainOk && <CloudRain className="w-3.5 h-3.5 text-amber-500" />}
                      <ChevronDown
                        className={`w-4 h-4 text-emerald-500/50 transition-transform ${isExpQ ? 'rotate-180' : ''}`}
                      />
                    </div>
                  </button>

                  {isExpQ && editingQueued === qs.id && (
                    <QueuedEditPanel
                      allProducts={props.products}
                      selectedProducts={editProducts}
                      rates={editRates}
                      units={editUnits}
                      labelFor={(pid) => labelFor(qs, pid)}
                      blocks={blocksOf(
                        editProducts,
                        qs.crops.map((qc) => qc.crop_id)
                      )}
                      notes={editNotes}
                      ingredientMap={ingMap}
                      onToggleProduct={(pid) => toggleEditProduct(qs, pid)}
                      onRateChange={(pid, rate) => setEditRates({ ...editRates, [pid]: rate })}
                      onNotesChange={setEditNotes}
                      onSave={async () => {
                        const lines = editProducts.map((pid) => ({
                          product_id: pid,
                          rate_applied: editRates[pid] || null,
                          rate_unit: editUnits[pid] ?? 'fl oz/gal',
                        }));
                        if (await saveQueuedEdit(qs.id, lines, editNotes)) setEditingQueued(null);
                      }}
                      onCancel={() => setEditingQueued(null)}
                      saving={logging === `edit-${qs.id}`}
                    />
                  )}
                  {isExpQ && editingQueued !== qs.id && (
                    <div className="border-t border-emerald-200/30 px-4 py-4 space-y-3">
                      <div className="flex flex-wrap gap-2">
                        {qs.products.map((qp) => (
                          <span
                            key={qp.product_id}
                            className="rounded-full text-xs font-medium px-2 py-0.5 bg-leaf-tint text-leaf-dk ring-1 ring-leaf-lt"
                          >
                            {productLabel(qp.product!.brand, ingMap.get(qp.product_id))}
                            {qp.rate_applied ? ` ${qp.rate_applied} ${qp.rate_unit}` : ''}
                          </span>
                        ))}
                      </div>

                      {props.weatherHourly.length > 0 && (
                        <div className="rounded-lg bg-card/60 p-3 ring-1 ring-leaf-lt">
                          <p className="text-xs font-medium tracking-widest uppercase text-emerald-600/60 mb-2">
                            Spray Windows
                          </p>
                          <SprayWindowTimeline hourly={props.weatherHourly} compact />
                        </div>
                      )}

                      <BlockLines
                        blocks={blocksOf(
                          qs.products.map((qp) => qp.product_id),
                          qs.crops.map((qc) => qc.crop_id)
                        )}
                      />

                      <div
                        className={`rounded-lg px-3 py-2 ring-1 text-xs ${rainOk ? 'bg-emerald-50/60 ring-emerald-200/40 text-emerald-700' : 'bg-amber-50 ring-amber-200/50 text-amber-700'}`}
                      >
                        <span className="font-semibold">Rain-fast:</span> Need {maxRainFast}h.
                        {hUntilRain !== null
                          ? ` Rain in ~${hUntilRain}h. ${rainOk ? 'OK.' : 'Tight — time carefully.'}`
                          : ' No rain forecast.'}
                      </div>

                      {coverages.length > 0 && (
                        <div className="text-xs text-emerald-700">
                          <span className="font-semibold">Coverage:</span>{' '}
                          {coverages.map((c) => `${c.brand} ${c.days}d`).join(', ')}
                        </div>
                      )}

                      <div className="flex gap-2">
                        <button
                          onClick={() =>
                            removeQueuedSpray({
                              id: qs.id,
                              planned_date: qs.planned_date,
                              notes: qs.notes,
                              products: qs.products.map((p) => ({
                                product_id: p.product_id,
                                rate_applied: p.rate_applied,
                                rate_unit: p.rate_unit,
                              })),
                              crops: qs.crops.map((c) => ({ crop_id: c.crop_id })),
                            })
                          }
                          disabled={logging === `remove-${qs.id}`}
                          aria-label="Remove queued spray"
                          className="rounded-lg py-2 px-3 text-xs font-medium text-terra-600 ring-1 ring-terra-200 hover:bg-terra-50 disabled:opacity-50 transition-colors"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                        <button
                          onClick={() => startEditQueued(qs)}
                          className="flex-1 rounded-lg py-2 text-xs font-medium text-emerald-700 ring-1 ring-emerald-300 hover:bg-emerald-50 transition-colors"
                        >
                          Edit
                        </button>
                        <button
                          onClick={() => logQueuedSpray(qs)}
                          disabled={logging === `queued-${qs.id}`}
                          className="flex-[2] bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-50 rounded-lg py-2 text-xs font-medium transition-colors"
                        >
                          {logging === `queued-${qs.id}` ? 'Logging...' : 'Log Spray'}
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* ── Step 1: Select Crops ── */}
      <section>
        {selectedCropIds.length === 0 && (
          <p className="text-sm text-muted-foreground mb-3">
            Select the crops you want to spray to see recommended products and mixes.
            {props.inventoryProductIds.length === 0 && (
              <span className="block mt-1 text-amber-700 font-medium">
                No products in inventory.{' '}
                <a href={withBase('/inventory')} className="underline">
                  Add products to your stock
                </a>{' '}
                to get recommendations.
              </span>
            )}
          </p>
        )}
        <div className="flex items-center justify-between mb-3">
          <SectionHeader as="h2" title="Select Crops" />
          {selectedCropIds.length < props.crops.length && (
            <button onClick={selectAll} className="text-xs text-leaf font-medium hover:text-leaf">
              Select all
            </button>
          )}
          {selectedCropIds.length > 0 && selectedCropIds.length === props.crops.length && (
            <button
              onClick={() => setSelectedCropIds([])}
              className="text-xs text-muted-foreground font-medium hover:text-foreground"
            >
              Clear
            </button>
          )}
        </div>

        {(!needCoverCount || props.seasonSprays.length > 0) && (
          <div className="mb-3 space-y-2 rounded-xl bg-card px-3 py-2 text-sm text-muted-foreground ring-1 ring-border/50">
            {!needCoverCount && (
              <p>
                Nothing needs cover right now
                {restingCount === props.crops.length ? ': every crop is dormant or finished.' : '.'}
              </p>
            )}
            {props.seasonSprays.map(({ job, weather }) => (
              <p key={`${job.does}|${job.on}`} className="text-foreground">
                <SeasonJobText job={job} weather={weather} />
              </p>
            ))}
          </div>
        )}

        <div className="space-y-4">
          {cropsByCategory(props.crops, props.cropGroups).map(({ category, crops: inCategory }) => {
            // Crops that need cover come first; the order is otherwise kept.
            const crops = [...inCategory].sort(
              (a, b) =>
                Number(props.seasonStates[b.id] === 'needs') -
                Number(props.seasonStates[a.id] === 'needs')
            );
            const Icon = AREA_STYLE[category].icon;
            return (
              <div key={category}>
                <div className="flex items-center gap-2 mb-2 px-0.5">
                  <Icon className="w-3 h-3 text-muted-foreground" />
                  <p className="text-xs font-semibold tracking-[0.16em] uppercase text-muted-foreground">
                    {category}
                  </p>
                  <span className="text-xs text-muted-foreground">{crops.length}</span>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  {crops.map((crop) => {
                    const selected = selectedCropIds.includes(crop.id);
                    const inBloom = props.cropStages[crop.id]?.includes('bloom');

                    const cropColors = colorsForCrop(crop.id);
                    const needs = props.seasonStates[crop.id] === 'needs';
                    // The Crops list's word for this crop, so the two screens agree.
                    const word = props.statusWords[crop.id] ?? null;
                    const spray = props.seasonSprays.find((s) => s.job.cropIds.includes(crop.id));
                    return (
                      <button
                        key={crop.id}
                        onClick={() => toggleCrop(crop.id)}
                        // The crop's deep tone marks a selected tile on light and its
                        // pale one on dark, where the deep tones sink into the card.
                        className={`relative flex items-center gap-2 rounded-xl px-3 py-3 text-left transition-all ring-1 ring-line shadow-sm [--mark:var(--crop-deep)] dark:[--mark:var(--crop-pale)] ${
                          selected ? 'shadow-md' : 'hover:ring-2'
                        }`}
                        style={{
                          ['--crop-deep' as string]: cropColors.border,
                          ['--crop-pale' as string]: cropColors.fill,
                          backgroundColor: selected ? `${cropColors.fill}40` : 'var(--card)',
                          boxShadow: selected ? 'inset 0 0 0 1.5px var(--mark)' : undefined,
                        }}
                      >
                        <div
                          className="flex items-center justify-center w-5 h-5 rounded-md border-2 transition-colors shrink-0"
                          style={{
                            backgroundColor: selected ? 'var(--mark)' : 'transparent',
                            borderColor: selected ? 'var(--mark)' : 'var(--ink-3)',
                          }}
                        >
                          {selected && <Check className="w-3 h-3 text-white dark:text-on-leaf" />}
                        </div>
                        <span className="min-w-0">
                          <span className="block font-medium text-sm truncate">{crop.name}</span>
                          {(needs || word) && (
                            <span className="block text-xs text-muted-foreground">
                              {needs && (
                                <span className="font-medium text-terra-600">
                                  {SEASON_LABEL.needs}
                                  {word ? ' · ' : ''}
                                </span>
                              )}
                              {word}
                              {spray &&
                                ` · ${spray.job.open ? 'spray optional now' : `spray from ${spray.job.from}`}`}
                            </span>
                          )}
                        </span>
                        {inBloom && (
                          <span className="inline-flex items-center gap-0.5 text-xs font-medium text-pink-600 ml-auto shrink-0">
                            <Flower2 className="w-3 h-3" aria-hidden="true" />
                            {/* The status word already says Bloom when it is the top stage. */}
                            {word === 'Bloom' ? null : 'Bloom'}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* ── Crop Needs Summary ── */}
      {showMixes && cropNeeds.length > 0 && (
        <section>
          <SectionHeader as="h2" title="Coverage Status" />
          <div className="space-y-1">
            {cropNeeds.map((cn) => {
              const cfg = urgencyConfig[cn.urgency];
              return (
                <div key={cn.crop.id} className="flex items-center gap-2 text-sm py-1">
                  <div className={`w-2 h-2 rounded-full shrink-0 ${cfg.dot}`} />
                  <span
                    className="inline-flex items-center rounded-full ring-1 text-xs font-semibold px-2 py-0.5"
                    style={cropPillStyle(cn.crop.id)}
                  >
                    {cn.crop.name}
                  </span>
                  <span className="text-xs text-muted-foreground ml-auto">
                    {cn.needsFungicide && cn.needsInsecticide
                      ? 'Fungicide + insecticide'
                      : cn.needsFungicide
                        ? 'Fungicide needed'
                        : cn.needsInsecticide
                          ? 'Insecticide needed'
                          : 'OK'}
                  </span>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* ── Mix Plans ── */}
      {showMixes && (
        <section ref={mixSectionRef}>
          {mixPlans.length === 0 ? (
            <div className="text-center py-10 space-y-3">
              {cropNeeds.some((cn) => cn.needsFungicide || cn.needsInsecticide) ? (
                <>
                  <div className="mx-auto w-14 h-14 rounded-full bg-amber-100 flex items-center justify-center">
                    <AlertTriangle className="w-8 h-8 text-amber-600" />
                  </div>
                  <p className="font-heading font-semibold text-base text-amber-800">
                    No matching products in inventory
                  </p>
                  <p className="text-sm text-muted-foreground mb-2">
                    {props.inventoryProductIds.length === 0
                      ? 'Your inventory is empty. Add products to get mix recommendations.'
                      : 'None of your stocked products can be sprayed on the selected crops.'}
                  </p>
                  <div className="flex gap-2 justify-center">
                    <a
                      href={withBase('/inventory')}
                      className="text-sm bg-emerald-600 text-white px-4 py-2 rounded-lg font-medium hover:bg-emerald-700 transition-colors"
                    >
                      Go to Inventory
                    </a>
                    {!planAhead && (
                      <button
                        onClick={() => setPlanAhead(true)}
                        className="text-sm text-leaf font-medium px-4 py-2 rounded-lg ring-1 ring-emerald-300 hover:bg-emerald-50 transition-colors"
                      >
                        Show all products
                      </button>
                    )}
                  </div>
                </>
              ) : (
                <>
                  <div className="mx-auto w-14 h-14 rounded-full bg-emerald-100 flex items-center justify-center">
                    <Shield className="w-8 h-8 text-leaf" />
                  </div>
                  <p className="font-heading font-semibold text-base text-emerald-800">
                    All selected crops are protected
                  </p>
                  <p className="text-sm text-muted-foreground mb-2">
                    No urgent sprays needed right now.
                  </p>
                  <button
                    onClick={() => setPlanAhead(true)}
                    className="text-sm text-leaf font-medium hover:text-leaf underline underline-offset-2"
                  >
                    Plan next spray anyway
                  </button>
                </>
              )}
            </div>
          ) : (
            <>
              <div className="flex items-baseline justify-between mb-3">
                <h2 className="text-xs font-semibold tracking-[0.18em] uppercase text-foreground/70">
                  Recommended Mixes
                  <span className="ml-2 text-muted-foreground font-normal tracking-normal normal-case">
                    {mixPlans.filter((p) => !dismissedMixes.includes(p.id)).length}
                  </span>
                </h2>
                {(dismissedMixes.length > 0 || removedProducts.length > 0) && (
                  <button
                    onClick={() => {
                      setDismissedMixes([]);
                      setRemovedProducts([]);
                    }}
                    className="text-xs text-leaf font-medium hover:text-leaf"
                  >
                    Reset
                  </button>
                )}
              </div>

              <div className="space-y-3 animate-stagger">
                {mixPlans
                  .filter((p) => !dismissedMixes.includes(p.id))
                  .map((plan, idx) => {
                    const activePlan = {
                      ...plan,
                      products: plan.products.filter(
                        (p) => !removedProducts.includes(`${plan.id}-${p.product.id}`)
                      ),
                    };
                    if (activePlan.products.length === 0) return null;

                    const isExpanded = effectiveExpanded === plan.id;
                    const isLogged = loggedMixes.includes(plan.id);
                    const interlocks = getInterlocks(
                      activePlan.products.map((p) => p.product.id),
                      activePlan.crops.map((c) => c.id)
                    );
                    const blocks = interlocks.filter((i) => i.severity === 'block');
                    const warnings = interlocks.filter((i) => i.severity === 'warning');

                    return (
                      <div
                        key={plan.id}
                        className={`rounded-xl bg-card shadow-sm ring-1 overflow-hidden transition-all ${
                          isLogged ? 'ring-emerald-300 bg-emerald-50/30' : 'ring-black/[0.04]'
                        }`}
                      >
                        {/* Header */}
                        <div className="flex items-center">
                          <button
                            onClick={() => setExpandedMix(isExpanded ? null : plan.id)}
                            className="flex-1 flex items-center gap-3 px-4 py-4 text-left hover:bg-muted/30 transition-colors"
                          >
                            <div className="flex items-center justify-center w-8 h-8 rounded-lg bg-emerald-50 ring-1 ring-emerald-200/50 shrink-0">
                              {isLogged ? (
                                <Check className="w-4 h-4 text-leaf" />
                              ) : (
                                <span className="text-sm font-heading font-semibold text-emerald-700">
                                  {idx + 1}
                                </span>
                              )}
                            </div>
                            <div className="flex-1 min-w-0">
                              {isLogged ? (
                                <p className="font-heading font-semibold text-sm text-emerald-700">
                                  Logged
                                </p>
                              ) : (
                                <div className="flex flex-wrap gap-1 items-baseline">
                                  {activePlan.crops.map((c) => (
                                    <span
                                      key={c.id}
                                      className="rounded-full text-xs font-semibold ring-1 px-2 py-0.5"
                                      style={cropPillStyle(c.id)}
                                    >
                                      {c.name}
                                    </span>
                                  ))}
                                </div>
                              )}
                              <p className="text-xs text-muted-foreground mt-0.5 truncate">
                                {activePlan.products.map((p) => p.product.brand).join(' + ')}
                                {' · '}
                                {activePlan.coverageTypes.join(' + ')}
                              </p>
                            </div>
                            <ChevronDown
                              className={`w-4 h-4 text-muted-foreground shrink-0 transition-transform ${isExpanded ? 'rotate-180' : ''}`}
                            />
                          </button>
                          {!isLogged && (
                            <button
                              onClick={() => setDismissedMixes([...dismissedMixes, plan.id])}
                              className="px-3 py-4 text-muted-foreground hover:text-terra-500 transition-colors shrink-0"
                              title="Skip this mix"
                            >
                              <X className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </div>

                        {/* Expanded */}
                        {isExpanded && !isLogged && (
                          <div className="border-t border-border/40">
                            {/* Products — flat rows with thin dividers, no nested cards */}
                            <div className="divide-y divide-border/30">
                              {activePlan.products.map((mp) => {
                                const key = `${plan.id}-${mp.product.id}`;
                                const rate = rates[key] ?? mp.suggestedRate;
                                const dose = calculateDose(rate, mp.rateUnit, sprayerGallons);
                                const inv = props.inventoryData.find(
                                  (i) => i.product_id === mp.product.id
                                );
                                const cost = inv
                                  ? doseCost(inv, rate, mp.rateUnit, sprayerGallons)
                                  : null;
                                const costStr = cost != null ? cost.toFixed(2) : null;

                                return (
                                  <div key={mp.product.id} className="px-4 py-3 space-y-2">
                                    {/* Row 1: identity + swap/remove */}
                                    <div className="flex items-start gap-3">
                                      <div
                                        className={`w-2 h-2 rounded-full shrink-0 mt-2 ${roleDot[mp.role] ?? 'bg-muted'}`}
                                      />
                                      <div className="flex-1 min-w-0">
                                        <div className="flex items-baseline gap-2 flex-wrap">
                                          <button
                                            onClick={() =>
                                              setSwapping({
                                                planId: plan.id,
                                                mixProduct: mp,
                                                groupIds: plan.cropGroupIds,
                                              })
                                            }
                                            className="font-medium text-sm text-left text-foreground hover:text-leaf transition-colors"
                                          >
                                            {productLabel(mp.product.brand, mp.ingredients)}
                                          </button>
                                          {resistanceGroups(mp.ingredients).map((g) => (
                                            <button
                                              key={g.label}
                                              type="button"
                                              onClick={() =>
                                                setGroupInfo({
                                                  scheme: g.scheme === 'IRAC' ? 'IRAC' : 'FRAC',
                                                  group: g.group,
                                                  productBrand: mp.product.brand,
                                                  modeOfAction: g.modeOfAction,
                                                })
                                              }
                                              className="inline-flex items-center gap-0.5 text-xs font-medium text-emerald-700 tabular-nums rounded-full px-2 py-0.5 ring-1 ring-emerald-200/50 hover:bg-emerald-50 hover:text-emerald-800 transition-colors"
                                              aria-label={`What is ${g.scheme} group ${g.group}?`}
                                              title={`Tap: what does ${g.label} mean?`}
                                            >
                                              {g.label}
                                              <span className="text-xs opacity-60">ⓘ</span>
                                            </button>
                                          ))}
                                        </div>
                                        <button
                                          onClick={() =>
                                            setSwapping({
                                              planId: plan.id,
                                              mixProduct: mp,
                                              groupIds: plan.cropGroupIds,
                                            })
                                          }
                                          className="text-xs text-muted-foreground capitalize text-left hover:text-foreground transition-colors"
                                        >
                                          {mp.role.replace('-', ' ')} · {mp.coverageType} · tap to
                                          swap
                                        </button>
                                      </div>
                                      {activePlan.products.length > 1 && (
                                        <button
                                          onClick={() =>
                                            setRemovedProducts([
                                              ...removedProducts,
                                              `${plan.id}-${mp.product.id}`,
                                            ])
                                          }
                                          className="p-1 -m-1 text-muted-foreground hover:text-terra-500 transition-colors shrink-0"
                                          title="Remove from mix"
                                        >
                                          <X className="w-3.5 h-3.5" />
                                        </button>
                                      )}
                                    </div>

                                    {/* Row 2: rate slider + editable numeric readout */}
                                    <div className="flex items-center gap-3">
                                      <input
                                        type="range"
                                        min={mp.rateMin ?? 0}
                                        max={mp.rateMax ?? rate * 2}
                                        step={0.05}
                                        value={rate}
                                        onChange={(e) =>
                                          setRates({ ...rates, [key]: parseFloat(e.target.value) })
                                        }
                                        aria-label={`Rate for ${mp.product.brand}`}
                                        className="flex-1 h-1.5 accent-emerald-600"
                                      />
                                      <div className="flex items-center gap-1 shrink-0">
                                        <input
                                          type="number"
                                          inputMode="decimal"
                                          min={mp.rateMin ?? 0}
                                          max={mp.rateMax ?? undefined}
                                          step={0.05}
                                          value={
                                            Number.isFinite(rate) ? Number(rate.toFixed(2)) : ''
                                          }
                                          onChange={(e) => {
                                            const v = parseFloat(e.target.value);
                                            setRates({
                                              ...rates,
                                              [key]: Number.isNaN(v) ? 0 : Math.max(0, v),
                                            });
                                          }}
                                          aria-label={`Rate for ${mp.product.brand} in ${mp.rateUnit}`}
                                          className="w-20 text-right text-xs font-mono tabular-nums rounded-md ring-1 ring-border/60 bg-card px-2 py-1 focus:outline-none focus:ring-2 focus:ring-emerald-400/50"
                                        />
                                        <span className="text-xs font-mono text-muted-foreground w-10 truncate">
                                          {mp.rateUnit.replace('/gal', '')}
                                        </span>
                                      </div>
                                    </div>

                                    {/* Row 3: dose inline */}
                                    <div className="flex items-baseline gap-2 text-xs">
                                      <ArrowRight className="w-3 h-3 text-ink-3 shrink-0" />
                                      <span className="text-muted-foreground">Add</span>
                                      <span className="font-heading font-semibold text-emerald-800">
                                        {dose.bestDisplay}
                                      </span>
                                      <span className="text-muted-foreground">
                                        to {dose.totalGallons} gal tank
                                      </span>
                                      <span className="text-muted-foreground ml-auto tabular-nums flex items-baseline gap-2">
                                        <span>{dose.mL}&nbsp;mL</span>
                                        {costStr ? (
                                          <button
                                            type="button"
                                            onClick={() => setInventoryEditProductId(mp.product.id)}
                                            className="text-emerald-700 font-medium hover:text-emerald-800 hover:underline"
                                            title="Edit price / inventory for this product"
                                          >
                                            ${costStr}
                                          </button>
                                        ) : (
                                          <button
                                            type="button"
                                            onClick={() => setInventoryEditProductId(mp.product.id)}
                                            className="text-xs text-ink-3 hover:text-leaf hover:underline font-medium"
                                            title="Enter inventory + price to estimate spray cost"
                                          >
                                            + price
                                          </button>
                                        )}
                                      </span>
                                    </div>
                                  </div>
                                );
                              })}
                            </div>

                            {/* Interlocks — inline warnings, above summary */}
                            {(blocks.length > 0 || warnings.length > 0) && (
                              <div className="px-4 pt-3 space-y-2">
                                {blocks.map((b, i) => (
                                  <div
                                    key={`b${i}`}
                                    className="flex items-start gap-2 text-xs leading-snug"
                                  >
                                    <AlertTriangle className="w-3.5 h-3.5 text-terra-500 shrink-0 mt-0.5" />
                                    <div>
                                      <span className="font-semibold text-terra-700">
                                        Blocked: {b.rule}.
                                      </span>
                                      <span className="text-terra-600/80"> {b.explanation}</span>
                                    </div>
                                  </div>
                                ))}
                                {warnings.map((w, i) => (
                                  <div
                                    key={`w${i}`}
                                    className="flex items-start gap-2 text-xs leading-snug"
                                  >
                                    <AlertTriangle className="w-3.5 h-3.5 text-amber-500 shrink-0 mt-0.5" />
                                    <div>
                                      <span className="font-semibold text-amber-700">
                                        {w.rule}.
                                      </span>
                                      <span className="text-warn"> {w.explanation}</span>
                                    </div>
                                  </div>
                                ))}
                              </div>
                            )}

                            {/* Footer: cost + PPE as subtle key: value pairs, no boxes */}
                            {(() => {
                              let totalCost = 0;
                              let hasCost = false;
                              for (const mp of activePlan.products) {
                                const inv = props.inventoryData.find(
                                  (i) => i.product_id === mp.product.id
                                );
                                if (!inv) continue;
                                const rate =
                                  rates[`${plan.id}-${mp.product.id}`] ?? mp.suggestedRate;
                                const c = doseCost(inv, rate, mp.rateUnit, sprayerGallons);
                                if (c != null) {
                                  totalCost += c;
                                  hasCost = true;
                                }
                              }
                              const wear = new Set<string>();
                              const noGear: string[] = [];
                              for (const { product } of activePlan.products) {
                                const items = Object.entries(product.ppe_requirements ?? {})
                                  .filter(([, v]) => v)
                                  .map(([k]) => k.replace(/_/g, ' '));
                                items.forEach((i) => wear.add(i));
                                if (items.length === 0) noGear.push(product.brand);
                              }
                              // None on file is not "nothing to wear".
                              if (noGear.length > 0)
                                wear.add(`see the label: ${noGear.join(', ')}`);
                              const ppe = [...wear].join(', ');
                              if (!hasCost && !ppe) return null;
                              return (
                                <dl className="px-4 pt-3 text-xs space-y-1">
                                  {hasCost && (
                                    <div className="flex items-baseline gap-2">
                                      <dt className="text-muted-foreground tracking-wide uppercase text-xs shrink-0 w-10">
                                        Cost
                                      </dt>
                                      <dd className="font-mono tabular-nums text-foreground">
                                        ${totalCost.toFixed(2)}
                                      </dd>
                                    </div>
                                  )}
                                  {ppe && (
                                    <div className="flex items-baseline gap-2">
                                      <dt className="text-muted-foreground tracking-wide uppercase text-xs shrink-0 w-10">
                                        PPE
                                      </dt>
                                      <dd className="text-muted-foreground">{ppe}</dd>
                                    </div>
                                  )}
                                </dl>
                              );
                            })()}

                            {/* Queue or Log */}
                            <div className="px-4 pt-3 pb-4">
                              {queuedMixId === plan.id ? (
                                <SprayTimingPanel
                                  plan={activePlan}
                                  cropUses={props.cropUses}
                                  weatherHourly={props.weatherHourly}
                                  notes={notes[plan.id] ?? ''}
                                  onNotesChange={(v) => setNotes({ ...notes, [plan.id]: v })}
                                  onLog={(vol) => handleLogMix(activePlan, vol)}
                                  onBack={() => setQueuedMixId(null)}
                                  logging={logging === plan.id}
                                  hasBlocks={blocks.length > 0}
                                  defaultVolume={sprayerGallons}
                                />
                              ) : (
                                <button
                                  onClick={() => handleQueueSpray(activePlan)}
                                  disabled={blocks.length > 0 || logging === plan.id}
                                  className="w-full bg-emerald-700 text-white hover:bg-emerald-800 disabled:opacity-50 rounded-xl h-10 font-medium text-sm transition-colors"
                                >
                                  {logging === plan.id ? 'Queuing...' : 'Queue This Spray'}
                                </button>
                              )}
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })}
              </div>
            </>
          )}
        </section>
      )}

      {/* ── Inventory / price quick-edit ── */}
      {inventoryEditProductId !== null && (
        <InventoryQuickEdit
          product={props.products.find((p) => p.id === inventoryEditProductId) ?? null}
          current={props.inventoryData.find((i) => i.product_id === inventoryEditProductId) ?? null}
          usedSince={props.usedSince}
          onClose={() => setInventoryEditProductId(null)}
          onSaved={() => {
            setInventoryEditProductId(null);
          }}
        />
      )}

      {/* ── FRAC / IRAC explanation ── */}
      {groupInfo && (
        <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center">
          <div
            className="fixed inset-0 bg-black/20 backdrop-blur-sm"
            onClick={() => setGroupInfo(null)}
          />
          <div className="relative w-full max-w-sm bg-popover rounded-t-2xl sm:rounded-2xl shadow-xl ring-1 ring-foreground/10 overflow-hidden">
            <div className="px-4 pt-4 pb-3 border-b border-border/40 flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="text-xs font-semibold tracking-[0.18em] uppercase text-foreground/70">
                  {groupInfo.scheme} Group {groupInfo.group}
                </p>
                <p className="font-heading font-semibold text-base mt-0.5 truncate">
                  {groupInfo.productBrand}
                </p>
              </div>
              <button
                onClick={() => setGroupInfo(null)}
                className="p-1 rounded-lg hover:bg-muted transition-colors shrink-0"
                aria-label="Close"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="px-4 py-3 space-y-3 text-sm">
              {groupInfo.modeOfAction && (
                <div>
                  <p className="text-xs font-semibold tracking-[0.18em] uppercase text-muted-foreground mb-1">
                    Mode of action
                  </p>
                  <p className="text-foreground/80 leading-snug">{groupInfo.modeOfAction}</p>
                </div>
              )}
              <div>
                <p className="text-xs font-semibold tracking-[0.18em] uppercase text-muted-foreground mb-1">
                  What this is
                </p>
                <p className="text-foreground/80 leading-snug">
                  {groupInfo.scheme === 'FRAC' ? (
                    <>
                      The <strong>Fungicide Resistance Action Committee</strong> (FRAC) classifies
                      fungicides by how they attack fungi. Two fungicides in the same FRAC group
                      share the same biochemical target, so pests resistant to one will also resist
                      the other. Rotate between different groups to slow resistance.
                    </>
                  ) : (
                    <>
                      The <strong>Insecticide Resistance Action Committee</strong> (IRAC) classifies
                      insecticides by their nerve or growth target in the insect. Two insecticides
                      in the same IRAC group share a target, so pests that become resistant to one
                      will also resist the other. Rotate groups across sprays.
                    </>
                  )}
                </p>
              </div>
              <div className="rounded-lg bg-emerald-50/60 ring-1 ring-emerald-200/40 px-3 py-2 text-xs text-emerald-800 leading-snug">
                <strong>Rotation tip:</strong> don&apos;t use Group {groupInfo.group} twice in a
                row. Pick a different {groupInfo.scheme} group next spray to keep resistance
                pressure low.
              </div>
              <a
                href={
                  groupInfo.scheme === 'FRAC'
                    ? 'https://www.frac.info/'
                    : 'https://irac-online.org/modes-of-action/'
                }
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-xs font-medium text-leaf hover:text-leaf"
              >
                Learn more on {groupInfo.scheme}.info
                <ArrowRight className="w-3 h-3" />
              </a>
            </div>
          </div>
        </div>
      )}

      {/* ── Substitution Picker ── */}
      {swapping && (
        <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center">
          <div
            className="fixed inset-0 bg-black/10 backdrop-blur-sm"
            onClick={() => setSwapping(null)}
          />
          <div className="relative w-full max-w-md max-h-[70vh] bg-popover rounded-t-2xl sm:rounded-2xl shadow-xl ring-1 ring-foreground/10 overflow-hidden flex flex-col">
            <div className="px-4 pt-4 pb-2 border-b border-border/40 flex items-center justify-between shrink-0">
              <div>
                <p className="text-xs font-medium tracking-widest uppercase text-muted-foreground">
                  Swap {swapping.mixProduct.role.replace('-', ' ')}
                </p>
                <p className="font-heading font-semibold text-sm">
                  Replace{' '}
                  {productLabel(swapping.mixProduct.product.brand, swapping.mixProduct.ingredients)}
                </p>
              </div>
              <button
                onClick={() => setSwapping(null)}
                className="p-2 rounded-lg hover:bg-muted transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-2">
              {(() => {
                const plan = mixPlans.find((p) => p.id === swapping.planId);
                if (!plan) return null;

                const otherIds = plan.products
                  .filter((p) => p.product.id !== swapping.mixProduct.product.id)
                  .map((p) => p.product.id);

                const hasPear = plan.crops.some((c) => c.name.toLowerCase().includes('pear'));

                const alts = getAlternatives(
                  swapping.groupIds,
                  swapping.mixProduct.role,
                  swapping.mixProduct.product.id,
                  otherIds,
                  plannerData,
                  hasPear
                );

                if (alts.length === 0) {
                  return (
                    <p className="text-sm text-muted-foreground text-center py-8">
                      No alternative products available for this role and crop group.
                    </p>
                  );
                }

                return alts.map((alt) => (
                  <button
                    key={alt.product.id}
                    onClick={() => {
                      if (!alt.blocked) {
                        substituteProduct(
                          swapping.groupIds,
                          swapping.mixProduct.role,
                          alt.product.id
                        );
                      }
                    }}
                    disabled={alt.blocked}
                    className={`w-full text-left rounded-xl px-3 py-3 mb-1 transition-all ${
                      alt.blocked
                        ? 'opacity-50 cursor-not-allowed bg-muted/30'
                        : 'hover:bg-emerald-50/60 hover:ring-1 hover:ring-emerald-200/50'
                    }`}
                  >
                    <div className="flex items-start gap-3">
                      <div className={`w-2 h-2 rounded-full mt-2 shrink-0 ${roleDot[alt.role]}`} />
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="font-medium text-sm">
                            {productLabel(alt.product.brand, alt.ingredients)}
                          </span>
                          {groupsText(alt.ingredients) && (
                            <span className="text-xs text-muted-foreground bg-parchment-100 px-2 py-0 rounded-full">
                              {groupsText(alt.ingredients)}
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-muted-foreground mt-0.5">
                          {alt.ingredients.map((i) => i.name).join(', ')}
                          {alt.ingredients[0]?.mode_of_action &&
                            ` — ${alt.ingredients[0].mode_of_action}`}
                        </p>
                        {alt.blocked && alt.blockReason && (
                          <p className="text-xs text-terra-600 mt-0.5 font-medium">
                            {alt.blockReason}
                          </p>
                        )}
                      </div>
                      {!alt.blocked && (
                        <ArrowRight className="w-3.5 h-3.5 text-emerald-500 shrink-0 mt-1" />
                      )}
                    </div>
                  </button>
                ));
              })()}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// Inline popover/dialog for editing a product's inventory + pricing without
// leaving the spray planner. If the product isn't in inventory yet, saving
// inserts a new row; otherwise it updates the existing one.
function InventoryQuickEdit({
  product,
  current,
  usedSince,
  onClose,
  onSaved,
}: {
  product: { id: number; brand: string } | null;
  current: {
    id: number;
    product_id: number;
    quantity: number;
    unit: string;
    bottle_size: number | null;
    cost_dollars: number | null;
  } | null;
  /** By stock row: a spray used it and its level was not updated since. */
  usedSince: Record<number, UsedSince>;
  onClose: () => void;
  onSaved: () => void;
}) {
  const router = useRouter();
  const { toast } = useToast();
  const [saving, setSaving] = useState(false);
  const [quantity, setQuantity] = useState(current?.quantity?.toString() ?? '');
  const [bottleSize, setBottleSize] = useState(current?.bottle_size?.toString() ?? '');
  const [cost, setCost] = useState(current?.cost_dollars?.toString() ?? '');
  const [unit, setUnit] = useState(current?.unit ?? 'fl oz');

  if (!product) return null;
  const unsure = current ? usedSince[current.id] : undefined;

  /** `levelIsRight`: the amount on hand was looked at and stands as it is. */
  async function save(levelIsRight = false) {
    setSaving(true);
    const supabase = createClient();
    const onHand = parseFloat(quantity) || 0;
    // The amount and its date are written only when it is set here: saving a
    // price alone must not vouch for a level nobody looked at.
    const setsLevel = !current || levelIsRight || onHand !== current.quantity;
    const payload = {
      bottle_size: bottleSize ? parseFloat(bottleSize) : null,
      cost_dollars: cost ? parseFloat(cost) : null,
      unit,
      bottle_unit: unit,
    };
    const level = { quantity: onHand, updated_at: stampAfter(new Date(), unsure?.at) };
    const { error } = current
      ? await supabase
          .from('treatment_inventory')
          .update(setsLevel ? { ...payload, ...level } : payload)
          .eq('id', current.id)
      : await supabase
          .from('treatment_inventory')
          .insert({ product_id: product!.id, ...payload, ...level });
    setSaving(false);
    if (error) {
      console.error('Inventory save failed:', error);
      toast({
        variant: 'error',
        title: "Couldn't save inventory",
        description: 'Please try again.',
      });
      return;
    }
    toast({ variant: 'success', title: 'Inventory updated', description: product!.brand });
    onSaved();
    router.refresh();
  }

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center">
      <div className="fixed inset-0 bg-black/20 backdrop-blur-sm" onClick={onClose} />
      <div className="relative w-full max-w-sm bg-popover rounded-t-2xl sm:rounded-2xl shadow-xl ring-1 ring-foreground/10 overflow-hidden">
        <div className="px-4 pt-4 pb-3 border-b border-border/40 flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-xs font-semibold tracking-[0.18em] uppercase text-foreground/70">
              Inventory & price
            </p>
            <p className="font-heading font-semibold text-base mt-0.5 truncate">{product.brand}</p>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded-lg hover:bg-muted transition-colors shrink-0"
            aria-label="Close"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="px-4 py-3 space-y-3">
          <div className="flex gap-2">
            <div className="flex-1">
              <label className="text-xs font-medium tracking-[0.14em] uppercase text-muted-foreground block mb-1">
                On hand
              </label>
              <input
                type="number"
                step="0.1"
                min="0"
                value={quantity}
                onChange={(e) => setQuantity(e.target.value)}
                placeholder="0"
                className="w-full h-10 rounded-lg ring-1 ring-border/60 bg-card px-3 text-sm tabular-nums focus:outline-none focus:ring-2 focus:ring-emerald-400/50"
              />
            </div>
            <div className="w-24">
              <label className="text-xs font-medium tracking-[0.14em] uppercase text-muted-foreground block mb-1">
                Unit
              </label>
              <select
                value={unit}
                onChange={(e) => setUnit(e.target.value)}
                className="w-full h-10 rounded-lg ring-1 ring-border/60 bg-card px-2 text-sm focus:outline-none"
              >
                {['fl oz', 'mL', 'gal', 'qt', 'pt', 'tbsp', 'tsp', 'oz', 'lb', 'g', 'packets'].map(
                  (u) => (
                    <option key={u} value={u}>
                      {u}
                    </option>
                  )
                )}
              </select>
            </div>
          </div>
          {unsure && (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <p className="min-w-0 flex-1 text-sm text-warn">
                Used {usedDay(unsure.day)}, level not updated. Set On hand to what is left.
              </p>
              <button
                type="button"
                onClick={() => save(true)}
                disabled={saving}
                className="inline-flex h-11 shrink-0 items-center rounded-full px-4 text-sm font-medium ring-1 ring-border/60"
              >
                Level is right
              </button>
            </div>
          )}
          <div className="flex gap-2">
            <div className="flex-1">
              <label className="text-xs font-medium tracking-[0.14em] uppercase text-muted-foreground block mb-1">
                Bottle size
              </label>
              <input
                type="number"
                step="0.1"
                min="0"
                value={bottleSize}
                onChange={(e) => setBottleSize(e.target.value)}
                placeholder={quantity || 'e.g. 32'}
                className="w-full h-10 rounded-lg ring-1 ring-border/60 bg-card px-3 text-sm tabular-nums focus:outline-none focus:ring-2 focus:ring-emerald-400/50"
              />
            </div>
            <div className="flex-1">
              <label className="text-xs font-medium tracking-[0.14em] uppercase text-muted-foreground block mb-1">
                Cost ($)
              </label>
              <input
                type="number"
                step="0.01"
                min="0"
                value={cost}
                onChange={(e) => setCost(e.target.value)}
                placeholder="0.00"
                className="w-full h-10 rounded-lg ring-1 ring-border/60 bg-card px-3 text-sm tabular-nums focus:outline-none focus:ring-2 focus:ring-emerald-400/50"
              />
            </div>
          </div>
          <p className="text-xs text-muted-foreground leading-snug">
            Bottle size is what you paid for; on-hand is what&apos;s left. If bottle size is blank,
            cost estimates fall back to on-hand as the basis.
          </p>
          <div className="flex gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="flex-1 h-10 rounded-lg ring-1 ring-border text-sm font-medium text-muted-foreground hover:bg-muted transition-colors"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={() => save()}
              disabled={saving}
              className="flex-[2] h-10 rounded-lg bg-emerald-600 text-white text-sm font-medium hover:bg-emerald-700 disabled:opacity-50 transition-colors"
            >
              {saving ? 'Saving…' : 'Save'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

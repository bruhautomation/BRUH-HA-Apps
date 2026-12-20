import {
  fetchWeather,
  getCurrentSprayRating,
  greetingFor,
  nextSprayOpening,
  rainAhead,
  freezeNights,
} from '@/lib/weather';
import { SPRAY_RATING, LOCATION } from '@/config/thresholds';
import { getSprayRecordsForCrop, computeCoverage } from '@/lib/protection';
import { buildPhiByProductGroup, computeCropPhi } from '@/lib/phi';
import { harvestSeason } from '@/lib/harvest-windows';
import {
  needsCoverageNow,
  dueTypes,
  mostlyResting,
  sprayMissing,
  groupStages,
} from '@/lib/coverage-season';
import { applyPhenology } from '@/lib/phenology';
import {
  fetchCrops,
  fetchCropGroups,
  fetchVarieties,
  fetchVarietyStages,
  fetchProducts,
  fetchProductIngredients,
  fetchActiveIngredients,
  fetchCropUses,
  fetchSprayHistory,
  fetchQueuedSprays,
  fetchLastPickDay,
  fetchInventory,
  buildIngredientMap,
} from '@/lib/queries';
import { VerdictHero } from '@/components/today/verdict-hero';
import {
  NeedsAttention,
  ComingUp,
  SprayConditions,
  WeatherUnavailable,
  OffSeason,
  type AttentionItem,
  type ComingUpItem,
} from '@/components/today/sections';
import { QueuedSprayCard } from '@/components/queued-spray-card';
import { RainSummaryLine } from '@/components/rain-tracker';
import { dailyRainfall } from '@/lib/rainfall';
import { offSeasonLines, headlineJob } from '@/lib/off-season';
import { lastPickDay } from '@/lib/last-pick';
import { lastSprayDay } from '@/lib/last-spray';
import { localDate } from '@/lib/ha/summary';
import { finishedForYear } from '@/lib/crop-season-state';
import { PageShell } from '@/components/ui/page-shell';
import { SectionHeader } from '@/components/ui/section-header';

export const dynamic = 'force-dynamic';

export default async function TodayPage() {
  const [
    weather,
    crops,
    cropGroups,
    varieties,
    varietyStages,
    products,
    productIngredients,
    activeIngredients,
    cropUses,
    { sprayEvents, sprayEventProducts, sprayEventCrops },
    { queuedSprays, queuedSprayProducts, queuedSprayCrops },
    lastDayPicks,
    allCrops,
    inventory,
  ] = await Promise.all([
    fetchWeather().catch(() => null),
    fetchCrops({ activeOnly: true }),
    fetchCropGroups(),
    fetchVarieties(),
    fetchVarietyStages(),
    fetchProducts(),
    fetchProductIngredients(),
    fetchActiveIngredients(),
    fetchCropUses(),
    fetchSprayHistory(),
    fetchQueuedSprays(),
    fetchLastPickDay().catch(() => []),
    // Names for every crop a past spray touched, retired ones included,
    // as the Home Assistant summary names them.
    fetchCrops(),
    // Your stock, for what the off-season jobs need; unread, the rows say nothing of it.
    fetchInventory().catch(() => null),
  ]);

  const cropGroupName = new Map(cropGroups.map((g) => [g.id, g.name]));
  const ingredientMap = buildIngredientMap(productIngredients, activeIngredients);
  const productBrand = (id: number) => products.find((p) => p.id === id)?.brand ?? 'a spray';
  const phiByProductGroup = buildPhiByProductGroup(cropUses);

  const now = new Date();
  // Stages advance with the Holly Springs phenology calendar (manual overrides kept).
  const effectiveStages = applyPhenology(varietyStages, varieties, crops, cropGroups, now);
  const groupStage = groupStages(cropGroups, now);

  // Per-crop protection + PHI (existing logic — not reimplemented)
  const cropData = crops.map((crop) => {
    const cropVarieties = varieties.filter((v) => v.crop_id === crop.id);
    const ownStages = cropVarieties.map((v) => {
      const vs = effectiveStages.find((s) => s.variety_id === v.id);
      return { stage: vs?.stage ?? 'dormant' };
    });
    // A crop with no varieties goes by its group's calendar (see cropStages).
    const fallback = groupStage(crop.crop_group_id);
    const stages = ownStages.length === 0 && fallback ? [{ stage: fallback }] : ownStages;
    const inBloom = stages.some((s) => s.stage === 'bloom');

    const sprayRecords = getSprayRecordsForCrop(
      crop.id,
      sprayEvents,
      sprayEventProducts,
      sprayEventCrops,
      products,
      ingredientMap
    );
    const precipHistory = weather?.precipHistory ?? [];
    // As-needed (manual) crops aren't monitored — skip their coverage entirely so
    // they never surface as "due" / "unprotected" on the dashboard.
    const monitorFung = crop.track_fungicide;
    const monitorIns = crop.track_insecticide;
    const fungicideCoverage = monitorFung
      ? computeCoverage(sprayRecords, 'fungicide', now, precipHistory)
      : null;
    const insecticideCoverage = monitorIns
      ? computeCoverage(sprayRecords, 'insecticide', now, precipHistory)
      : null;
    const phi = computeCropPhi(
      crop.id,
      crop.crop_group_id,
      sprayEvents,
      sprayEventProducts,
      sprayEventCrops,
      phiByProductGroup,
      productBrand,
      now
    );

    const inSeason = harvestSeason(crop.id, cropVarieties, now).inSeason;
    // Dormant and post-harvest crops are resting: no coverage nags for them.
    const active = needsCoverageNow(stages);

    return {
      crop,
      active,
      varieties: cropVarieties,
      stages,
      inBloom,
      monitorFung,
      monitorIns,
      fungicideCoverage,
      insecticideCoverage,
      phi,
      inSeason,
    };
  });

  // ── Hero inputs ──
  const currentRating = weather ? getCurrentSprayRating(weather.current, weather.hourly) : null;
  const bloomCrops = cropData.filter((c) => c.inBloom).map((c) => c.crop.name);
  // Only count crops whose fruit is in season — a PHI is irrelevant otherwise.
  const phiCount = cropData.filter((c) => c.phi.active && c.inSeason).length;

  let weatherBlocker: string | null = null;
  if (weather) {
    if (weather.current.windSpeed > SPRAY_RATING.windPoor) {
      weatherBlocker = `Too windy — wind ${Math.round(weather.current.windSpeed)} mph.`;
    } else if (weather.current.temp < SPRAY_RATING.tempMinPoor) {
      weatherBlocker = `Too cold — ${Math.round(weather.current.temp)}°F.`;
    } else if (weather.current.temp > SPRAY_RATING.tempMaxPoor) {
      weatherBlocker = `Too hot — ${Math.round(weather.current.temp)}°F.`;
    } else if (weather.current.precipitation > 0) {
      weatherBlocker = 'Currently raining.';
    } else if (weather.current.isDay === false) {
      weatherBlocker = 'It is dark now.';
    }
  }

  // Crops whose coverage has lapsed (red) — or brand-new crops with no history.
  const urgent = cropData
    .filter((c) => c.active)
    .map((c) => ({
      cropId: c.crop.id,
      cropName: c.crop.name,
      // A monitored type with lapsed (red) coverage — or no history at all — is due.
      missing: sprayMissing({
        active: c.active,
        inBloom: c.inBloom,
        monitorFung: c.monitorFung,
        monitorIns: c.monitorIns,
        fung: c.fungicideCoverage,
        ins: c.insecticideCoverage,
      }),
    }))
    .filter((u) => u.missing.length > 0);
  const fungDue = urgent.filter((u) => u.missing.includes('fungicide')).map((u) => u.cropName);
  const insDue = urgent.filter((u) => u.missing.includes('insecticide')).map((u) => u.cropName);
  // Crop ids behind the hero's "Plan a spray" CTA, so the planner opens
  // pre-loaded with exactly what's due instead of an empty picker.
  const dueCropIds = urgent.map((u) => u.cropId);
  // "Good to spray" only matters when something actually needs spraying — when
  // nothing's due we drop the spray-readiness rating and the spray-window card
  // rather than tell you conditions are great for a spray you don't need.
  const somethingDue = urgent.length > 0;

  // Soonest expiring healthy coverage
  const coverageExpiries = cropData
    .flatMap((c) => {
      const out: ComingUpItem[] = [];
      if (c.fungicideCoverage && c.fungicideCoverage.daysRemaining > 0)
        out.push({
          cropId: c.crop.id,
          cropName: c.crop.name,
          type: 'fungicide',
          daysLeft: c.fungicideCoverage.daysRemaining,
        });
      if (c.insecticideCoverage && c.insecticideCoverage.daysRemaining > 0)
        out.push({
          cropId: c.crop.id,
          cropName: c.crop.name,
          type: 'insecticide',
          daysLeft: c.insecticideCoverage.daysRemaining,
        });
      return out;
    })
    .sort((a, b) => a.daysLeft - b.daysLeft);
  const upcoming = coverageExpiries[0] ?? null;

  // "Unprotected" = a monitored crop where every tracked type still lacks coverage.
  // As-needed crops are intentionally manual, so they never count here.
  const unprotectedCount = cropData.filter(
    (c) =>
      c.active &&
      (c.monitorFung || c.monitorIns) &&
      (!c.monitorFung || !c.fungicideCoverage) &&
      (!c.monitorIns || !c.insecticideCoverage)
  ).length;

  // ── Needs attention — lapsed (red) or degrading (yellow) ──
  const attention: AttentionItem[] = [];
  for (const c of cropData) {
    if (!c.active) continue;
    const soon: string[] = [];
    const fc = c.fungicideCoverage,
      ic = c.insecticideCoverage;
    const dueNow = dueTypes({
      active: c.active,
      inBloom: c.inBloom,
      fung: fc,
      ins: ic,
    });
    const due = dueNow.map((t) => (t === 'fungicide' ? 'Fungicide' : 'Insecticide'));
    if (fc?.status === 'yellow') soon.push('Fungicide');
    if (!c.inBloom && ic?.status === 'yellow') soon.push('Insecticide');
    if (due.length || soon.length) {
      attention.push({
        cropId: c.crop.id,
        cropName: c.crop.name,
        cropGroup: c.crop.crop_group_id ? (cropGroupName.get(c.crop.crop_group_id) ?? null) : null,
        due,
        soon,
        inBloom: c.inBloom,
      });
    }
  }
  attention.sort(
    (a, b) =>
      (b.due.length ? 1 : 0) - (a.due.length ? 1 : 0) || a.cropName.localeCompare(b.cropName)
  );

  // ── Coming up — healthy coverage countdowns ──
  const comingUp: ComingUpItem[] = cropData
    .flatMap((c) => {
      const out: ComingUpItem[] = [];
      if (c.fungicideCoverage?.status === 'green' && c.fungicideCoverage.daysRemaining > 0)
        out.push({
          cropId: c.crop.id,
          cropName: c.crop.name,
          type: 'fungicide',
          daysLeft: c.fungicideCoverage.daysRemaining,
        });
      if (
        !c.inBloom &&
        c.insecticideCoverage?.status === 'green' &&
        c.insecticideCoverage.daysRemaining > 0
      )
        out.push({
          cropId: c.crop.id,
          cropName: c.crop.name,
          type: 'insecticide',
          daysLeft: c.insecticideCoverage.daysRemaining,
        });
      return out;
    })
    .sort((a, b) => a.daysLeft - b.daysLeft)
    .slice(0, 4);

  // ── Queued sprays ──
  const queuedSprayData = queuedSprays.map((qs) => {
    const qProducts = queuedSprayProducts
      .filter((qp) => qp.queued_spray_id === qs.id)
      .map((qp) => ({ ...qp, product: products.find((p) => p.id === qp.product_id) }))
      .filter((qp) => qp.product);
    const qCrops = queuedSprayCrops
      .filter((qc) => qc.queued_spray_id === qs.id)
      .map((qc) => ({ ...qc, crop: crops.find((c) => c.id === qc.crop_id) }))
      .filter((qc) => qc.crop);
    const coverageDays = qProducts.map((qp) => ({
      brand: qp.product!.brand,
      days: qp.product!.cover_spray_interval_days ?? 14,
    }));
    const phiImpacts = qProducts.flatMap((qp) =>
      qCrops
        .map((qc) => {
          const use = cropUses.find(
            (cu) => cu.product_id === qp.product_id && cu.crop_group_id === qc.crop?.crop_group_id
          );
          return use?.phi_days && use.phi_days > 0
            ? { cropName: qc.crop!.name, productName: qp.product!.brand, phiDays: use.phi_days }
            : null;
        })
        .filter(Boolean)
    );
    return {
      id: qs.id,
      notes: qs.notes,
      createdAt: qs.created_at,
      products: qProducts.map((qp) => ({
        brand: qp.product!.brand,
        rateApplied: qp.rate_applied,
        rateUnit: qp.rate_unit,
        ingredients: ingredientMap.get(qp.product_id) ?? [],
      })),
      crops: qCrops.map((qc) => qc.crop!.name),
      coverageDays,
      phiImpacts,
    };
  });

  // Greet in the orchard's local timezone — the server runs in UTC, which would
  // otherwise read "Good afternoon" during the user's actual morning.
  const localHour = Number(
    new Intl.DateTimeFormat('en-US', {
      timeZone: LOCATION.timezone,
      hour: '2-digit',
      hourCycle: 'h23',
    }).format(now)
  );
  const greeting = greetingFor(localHour, weather?.current.isDay);
  const dateFull = new Intl.DateTimeFormat('en-US', {
    timeZone: LOCATION.timezone,
    weekday: 'long',
    month: 'long',
    day: 'numeric',
  }).format(now);

  // 30-day rainfall summary + watering advice for the home-page Rainfall card.
  const rainDaily = dailyRainfall(weather?.precipHistory ?? [], 30);
  const dailyHighs = (weather?.daily ?? [])
    .map((d) => d.tempHigh)
    .filter((t): t is number => typeof t === 'number');
  const avgHigh7 = dailyHighs.length
    ? dailyHighs.slice(0, 7).reduce((s, t) => s + t, 0) / Math.min(7, dailyHighs.length)
    : null;

  // Freezing nights ahead. One within 24 hours is Today's headline (it
  // outranks an all-clear), and the off-season list then leaves it out.
  const freezes = weather ? freezeNights(weather.hourly, weather.daily, now) : [];
  const freezeSoon = freezes.find((f) => f.within24h) ?? null;

  // Off season: no crop is growing. The watering tip is left out (there is
  // nothing drawing on the soil) and Today says what it can instead.
  const anyGrowing = cropData.some((c) => c.active);
  const offSeason = anyGrowing
    ? []
    : offSeasonLines({
        now,
        crops: cropData.map((c) => {
          const groupName = c.crop.crop_group_id
            ? (cropGroupName.get(c.crop.crop_group_id) ?? null)
            : null;
          return {
            name: c.crop.name,
            groupName,
            stage: c.stages[0]?.stage ?? 'dormant',
            finished: finishedForYear({
              name: c.crop.name,
              groupName,
              stages: c.stages.map((s) => s.stage),
            }),
          };
        }),
        freezes: freezes.filter((f) => f !== freezeSoon),
        onHand: inventory
          ? inventory
              .filter((row) => (Number(row.quantity) || 0) > 0)
              .map((row) => ingredientMap.get(row.product_id) ?? [])
          : null,
        lastSpray: lastSprayDay({
          events: sprayEvents,
          eventProducts: sprayEventProducts,
          eventCrops: sprayEventCrops,
          today: localDate(now, LOCATION.timezone),
          productName: (id) => products.find((x) => x.id === id)?.brand,
          cropName: (id) => allCrops.find((x) => x.id === id)?.name,
        }),
        lastPick: lastPickDay(
          lastDayPicks,
          (h) => {
            const cropId = h.crop_id ?? varieties.find((v) => v.id === h.variety_id)?.crop_id;
            return allCrops.find((c) => c.id === cropId)?.name;
          },
          LOCATION.timezone
        ),
      });
  const showWatering = rainDaily.length > 0 && anyGrowing;
  // Every crop resting: the headline says so instead of "protected", and
  // names the dated job that is open now or starts soonest.
  const restingJob = headlineJob(offSeason);

  const hasLeft = attention.length > 0 || comingUp.length > 0 || offSeason.length > 0;
  const hasRight = somethingDue || queuedSprayData.length > 0 || showWatering;

  return (
    <PageShell stagger title="Today" meta={`${greeting} · ${dateFull}`}>
      <VerdictHero
        rating={currentRating}
        dark={weather?.current.isDay === false}
        temp={weather?.current.temp ?? null}
        wind={weather?.current.windSpeed ?? null}
        fungDue={fungDue}
        insDue={insDue}
        dueCropIds={dueCropIds}
        bloomCrops={bloomCrops}
        weatherBlocker={weatherBlocker}
        nextOpening={weather ? (nextSprayOpening(weather.hourly, now)?.label ?? null) : null}
        weatherUnavailable={!weather}
        upcoming={upcoming}
        unprotectedCount={unprotectedCount}
        totalCrops={cropData.length}
        phiCount={phiCount}
        freeze={freezeSoon ? { word: freezeSoon.word, low: freezeSoon.low } : null}
        resting={cropData.length > 0 && !anyGrowing}
        restingJob={restingJob}
      />

      <div className={`detail-grid${hasLeft && hasRight ? '' : ' is-single'}`}>
        {hasLeft && (
          <div className="sections">
            <NeedsAttention items={attention} />
            <ComingUp items={comingUp} />
            <OffSeason lines={offSeason} />
          </div>
        )}
        {hasRight && (
          <div className="sections">
            {somethingDue &&
              (weather ? (
                <SprayConditions
                  rating={currentRating}
                  temp={weather.current.temp}
                  wind={weather.current.windSpeed}
                  humidity={weather.current.humidity}
                  description={weather.current.description}
                  dark={weather.current.isDay === false}
                  hourly={weather.hourly}
                  daily={weather.daily}
                />
              ) : (
                <WeatherUnavailable />
              ))}
            {queuedSprayData.length > 0 && (
              <section className="sec">
                <SectionHeader title="Queued sprays" meta={queuedSprayData.length} />
                <div className="stack">
                  {queuedSprayData.map((qs) => (
                    <QueuedSprayCard key={qs.id} spray={qs} />
                  ))}
                </div>
              </section>
            )}
            {showWatering && (
              <section className="sec">
                <RainSummaryLine
                  daily={rainDaily}
                  avgHighF={avgHigh7}
                  humidityPct={weather?.current?.humidity ?? null}
                  dormant={mostlyResting(cropData.map((c) => c.stages))}
                  ahead={weather ? rainAhead(weather.hourly, weather.daily, now) : null}
                />
              </section>
            )}
          </div>
        )}
      </div>
    </PageShell>
  );
}

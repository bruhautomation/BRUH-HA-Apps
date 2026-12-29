import {
  fetchWeather,
  getCurrentSprayRating,
  currentSprayReason,
  nextSprayOpening,
  daySprayWindows,
  dayHoldCauses,
  rainAhead,
  nextRainLabel,
  suitableDayText,
  sprayWait,
  dayIconCode,
  snowText,
  snowLeftToday,
  SHORT_SPRAY_WINDOW_HOURS,
} from '@/lib/weather';
import { anySprayDue } from '@/lib/spray-due';
import { fetchCrops, fetchVarieties, fetchVarietyStages, fetchCropGroups } from '@/lib/queries';
import { applyPhenology } from '@/lib/phenology';
import { mostlyResting, cropStages, groupStages, needsCoverageNow } from '@/lib/coverage-season';
import { dailyRainfall, rainfallSummary } from '@/lib/rainfall';
import { nextSprayJob, restingCrops } from '@/lib/off-season';
import { RatingNow, RatingPill } from '@/components/status';
import { SprayWindow3Day } from '@/components/today/spray-window-3day';
import { RainTracker } from '@/components/rain-tracker';
import { Wind, Droplets, CloudRain, Thermometer, Sprout } from 'lucide-react';
import { PageShell } from '@/components/ui/page-shell';
import { KeepFresh } from '@/components/shell/keep-fresh';
import { SectionHeader } from '@/components/ui/section-header';

export const dynamic = 'force-dynamic';

/** The icon for a weather code; after sunset a clear or mostly clear sky is a moon. */
function wxEmoji(code: number, dark = false): string {
  if (dark && code <= 1) return '🌙';
  if (dark && code === 2) return '☁️';
  if (code === 0) return '☀️';
  if (code <= 2) return '🌤️';
  if (code === 3) return '☁️';
  if (code === 45 || code === 48) return '🌫️';
  if (code >= 51 && code <= 57) return '🌦️';
  if (code >= 61 && code <= 67) return '🌧️';
  if ((code >= 71 && code <= 77) || code === 85 || code === 86) return '❄️';
  if (code >= 80 && code <= 82) return '🌧️';
  if (code >= 95) return '⛈️';
  return '☁️';
}

export default async function WeatherPage() {
  const [weather, crops, varieties, varietyStages, cropGroups] = await Promise.all([
    fetchWeather().catch(() => null),
    fetchCrops({ activeOnly: true }).catch(() => []),
    fetchVarieties().catch(() => []),
    fetchVarietyStages().catch(() => []),
    fetchCropGroups().catch(() => []),
  ]);
  if (!weather) {
    return (
      <PageShell title="Weather">
        <div className="card panel text-center text-ink-3">Weather is unavailable right now.</div>
      </PageShell>
    );
  }

  const { current, hourly, daily, precipHistory } = weather;
  const now = new Date();
  const rating = getCurrentSprayRating(current, hourly, now);
  const reason = currentSprayReason(current, hourly, now);
  const opening = nextSprayOpening(hourly);

  // When the next rain is due, counted from now (hours already over are not ahead).
  const nextRain = nextRainLabel(hourly);

  // Per-day spray windows for the forecast strip: the same good-hour rule as the
  // banner's next opening, and only when Today would ask for a spray at all.
  const sprayDue = await anySprayDue(precipHistory).catch(() => false);
  const dayWindows = sprayDue ? daySprayWindows(hourly) : new Map();
  const dayHolds = sprayDue ? dayHoldCauses(hourly) : new Map<string, string>();
  const forecastDates = new Set(hourly.map((h) => h.time.slice(0, 10)));

  const rainDaily = dailyRainfall(precipHistory, 30);
  // Rain the forecast still expects today: its hours after the current one.
  const todayAhead = rainAhead(hourly, [], new Date(), { days: 0 }).inches;
  const avgHigh7 = daily.length
    ? daily.slice(0, 7).reduce((s, d) => s + d.tempHigh, 0) / Math.min(7, daily.length)
    : null;

  // Most of the garden resting (dormant or past harvest) today, by the same
  // stage calendar Today and Crops use.
  const effectiveStages = applyPhenology(varietyStages, varieties, crops, cropGroups, new Date());
  const groupStage = groupStages(cropGroups, new Date());
  const stagesByCrop = crops.map((c) =>
    cropStages(c.id, varieties, effectiveStages, groupStage(c.crop_group_id)).map((stage) => ({
      stage,
    }))
  );
  const dormant = mostlyResting(stagesByCrop);
  // No crop growing: no watering advice, as on Today.
  const growing = stagesByCrop.some((s) => needsCoverageNow(s));
  // With nothing due, the spray window draws no hours (green cells would
  // offer a spray no crop needs) and names the next sprayer job instead, from
  // the resting crops' own calendar, as Today's headline does. That calendar
  // knows nothing of the weather, so the first day that suits is said beside it.
  const nextSpray = sprayDue
    ? null
    : nextSprayJob(
        restingCrops(
          crops.map((crop, i) => ({ crop, stages: stagesByCrop[i] })),
          cropGroups
        ),
        new Date()
      );
  const suitableDay = nextSpray ? suitableDayText(weather, nextSpray.on) : null;
  // While that spray waits, the card below never says now is good for one.
  const wait = nextSpray ? sprayWait(weather, nextSpray.on) : null;
  const showWindow = sprayDue || nextSpray != null;
  const rainSummary = rainDaily.length ? rainfallSummary(rainDaily, { dormant }) : null;

  // Good now by the grid's own rule: a good rating in daylight (the grid greys dark hours).
  const dark = current.isDay === false;
  const goodNow = (rating === 'EXCELLENT' || rating === 'GOOD') && !dark;

  return (
    <PageShell stagger title="Weather" meta="Home orchard">
      <KeepFresh />
      {/* spray-window recommendation: a call to spray only when Today would
          ask for one; otherwise a quiet note that nothing is due. */}
      {sprayDue ? (
        <div className="window-rec">
          <div className="wr-ico">
            <Sprout className="size-5" />
          </div>
          <div>
            <div className="wr-title">
              {goodNow
                ? 'Good to spray now'
                : opening
                  ? `Next opening: ${opening.label}`
                  : 'Hold off: no good window in the next 3 days'}
            </div>
            <div className="wr-sub">
              {goodNow
                ? `Conditions are ${rating.toLowerCase()} — ${Math.round(current.temp)}°, wind ${Math.round(current.windSpeed)} mph.`
                : dark
                  ? 'It is dark now. The 3-day window below shows the hours ahead.'
                  : `${reason?.badge}. Check the 3-day window below.`}
            </div>
          </div>
          <div className="ml-auto">
            <RatingPill rating={rating} dark={dark} />
          </div>
        </div>
      ) : (
        <div className="window-rec quiet">
          <div className="wr-ico">
            <Sprout className="size-5" />
          </div>
          <div>
            <div className="wr-title">No spraying due</div>
            <div className="wr-sub">
              {crops.length > 0 && !growing
                ? 'Every crop is dormant or finished for the year.'
                : 'Nothing needs cover right now.'}
            </div>
          </div>
        </div>
      )}

      <div className={`wx-hero${showWindow ? '' : ' is-single'}`}>
        {/* conditions now */}
        <div className="card panel">
          <div className="mb-3 flex items-center gap-3">
            <div className="text-(length:--fs-display)">{wxEmoji(current.weatherCode, dark)}</div>
            <div>
              <div className="font-display text-2xl font-semibold leading-none">
                {Math.round(current.temp)}°
              </div>
              <div className="text-sm text-ink-3">{current.description}</div>
            </div>
            <div className="ml-auto text-right">
              <RatingNow
                rating={rating}
                dark={dark}
                quiet={!sprayDue}
                wait={wait}
                reason={reason?.badge ?? null}
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-px overflow-hidden rounded-md bg-line">
            <Metric
              icon={<Wind className="size-3.5" />}
              k="Wind"
              v={`${Math.round(current.windSpeed)} mph`}
            />
            <Metric
              icon={<Droplets className="size-3.5" />}
              k="Humidity"
              v={`${Math.round(current.humidity)}%`}
            />
            <Metric
              icon={<CloudRain className="size-3.5" />}
              k="Next rain"
              v={nextRain ?? 'none in the next 3 days'}
            />
            <Metric
              icon={<Thermometer className="size-3.5" />}
              k="Today"
              v={`${Math.round(daily[0]?.tempHigh ?? current.temp)}° / ${Math.round(daily[0]?.tempLow ?? current.temp)}°`}
            />
          </div>
        </div>

        {/* 3-day spray window: the hours while a spray is due; otherwise the
            next sprayer job and its date, and no hours. */}
        {showWindow && (
          <div className="card panel">
            <SectionHeader
              inCard
              icon={<Sprout className="size-4 text-leaf" />}
              title={sprayDue ? '3-day spray window' : 'Next spray'}
            />
            {sprayDue ? (
              <SprayWindow3Day hourly={hourly} daily={daily} />
            ) : (
              nextSpray && (
                <div className="sw3-rest">
                  <div className="sw3-rest-head">
                    {nextSpray.open ? 'From now, if you want it' : `From ${nextSpray.from}`}
                  </div>
                  <div>
                    {nextSpray.names}: {nextSpray.does[0].toLowerCase()}
                    {nextSpray.does.slice(1)}.
                  </div>
                  {suitableDay && <div>{suitableDay}</div>}
                  <div className="text-ink-3">
                    Hour-by-hour spray conditions show here while a crop needs cover.
                  </div>
                </div>
              )
            )}
          </div>
        )}
      </div>

      {/* forecast strip */}
      <section className="sec">
        <SectionHeader title="7-day forecast" />
        <div
          className="forecast-strip"
          style={{ ['--fc-cols' as string]: Math.min(7, daily.length) }}
        >
          {daily.slice(0, 7).map((d, i) => {
            const snow = snowText(i === 0 ? snowLeftToday(hourly) : d.snowfall);
            const win = dayWindows.get(d.date);
            const chip = !sprayDue
              ? null
              : win
                ? win.hours < SHORT_SPRAY_WINDOW_HOURS
                  ? { cls: 'ok', txt: `Short ${win.label}` }
                  : { cls: 'good', txt: `Spray ${win.label}` }
                : forecastDates.has(d.date)
                  ? {
                      cls: 'no',
                      txt: dayHolds.has(d.date)
                        ? `Hold: ${dayHolds.get(d.date)}`
                        : i === 0
                          ? 'Hold: day over'
                          : 'Hold',
                    }
                  : null;
            return (
              <div key={d.date} className={`fc-day${i === 0 ? ' today' : ''}`}>
                <div className="fc-dow">
                  {i === 0
                    ? 'Today'
                    : new Date(d.date + 'T12:00:00').toLocaleDateString('en-US', {
                        weekday: 'short',
                      })}
                </div>
                <div className="fc-date">
                  {new Date(d.date + 'T12:00:00').toLocaleDateString('en-US', {
                    month: 'numeric',
                    day: 'numeric',
                  })}
                </div>
                <div className="fc-ico">
                  {/* Today's tile is the sky as it is now, so it matches the icon above. */}
                  {i === 0 ? wxEmoji(current.weatherCode, dark) : wxEmoji(dayIconCode(d))}
                </div>
                <div className="fc-hi">{Math.round(d.tempHigh)}°</div>
                <div className="fc-lo">{Math.round(d.tempLow)}°</div>
                {/* Today's tile is the rain still to come (the Rainfall card has
                    what has fallen); every other day is its whole forecast. */}
                {i === 0
                  ? todayAhead > 0.01 && (
                      <div className="fc-rain" title="Rain and melted snow still expected today">
                        {todayAhead.toFixed(2)}″ more
                      </div>
                    )
                  : d.precipSum > 0.01 && (
                      <div className="fc-rain" title="Rain and melted snow forecast for the day">
                        {d.precipSum.toFixed(2)}″
                      </div>
                    )}
                {/* Snow is said in words: the amount above is water, rain and snow together. */}
                {snow && <div className="fc-rain">{snow}</div>}
                {chip && <div className={`fc-spray ${chip.cls}`}>{chip.txt}</div>}
              </div>
            );
          })}
        </div>
      </section>

      {/* rainfall */}
      {rainSummary && (
        <RainTracker
          daily={rainDaily}
          summary={rainSummary}
          avgHighF={avgHigh7}
          humidityPct={current.humidity}
          dormant={dormant}
          growing={growing}
          ahead={rainAhead(hourly, daily)}
        />
      )}
    </PageShell>
  );
}

function Metric({ icon, k, v }: { icon: React.ReactNode; k: string; v: string }) {
  return (
    <div className="bg-card px-4 py-3">
      <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.05em] text-ink-3">
        {icon} {k}
      </div>
      <div className="mono mt-0.5 text-base font-semibold">{v}</div>
    </div>
  );
}

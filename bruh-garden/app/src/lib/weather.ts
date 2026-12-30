import { LOCATION, SPRAY_RATING } from '@/config/thresholds';
import { gardenStamp } from '@/lib/garden-clock';

export type SprayRating = 'EXCELLENT' | 'GOOD' | 'FAIR' | 'POOR';

export interface CurrentConditions {
  temp: number; // Fahrenheit
  windSpeed: number; // mph
  humidity: number; // percent
  precipitation: number; // inches in last hour
  weatherCode: number;
  description: string;
  /** Daylight at the garden right now (absent in data fetched before it was asked for). */
  isDay?: boolean;
}

export interface HourlyForecast {
  time: string; // ISO string
  temp: number;
  windSpeed: number;
  humidity: number;
  precipitation: number;
  /** Depth of snow that falls in the hour, inches; absent in data fetched before it was asked for. */
  snowfall?: number;
  weatherCode: number;
  /** Daylight during this hour, from the forecast; absent means unknown. */
  isDay?: boolean;
}

export interface DailyForecast {
  date: string; // YYYY-MM-DD
  tempHigh: number;
  tempLow: number;
  precipSum: number;
  /** Depth of snow over the day, inches: its hours added up. */
  snowfall?: number;
  precipChance: number; // max chance of precip that day, %
  windSpeedMax: number;
  weatherCode: number;
  /** "YYYY-MM-DDTHH:MM" on the garden's clock; absent in data fetched without them. */
  sunrise?: string;
  sunset?: string;
}

export interface WeatherData {
  current: CurrentConditions;
  /** The next three days, from this midnight. */
  hourly: HourlyForecast[];
  /** The forecast's hours after those, to the end of its last day. */
  hourlyLater: HourlyForecast[];
  daily: DailyForecast[];
  precipHistory: Array<{ time: string; precipitation: number }>;
}

/** How long one reading of the weather is used by every screen. */
const WEATHER_FRESH_MS = 10 * 60 * 1000;
/** How old a reading may be and still stand in when Open-Meteo cannot answer. */
const WEATHER_STALE_MS = 2 * 60 * 60 * 1000;
/** How long Open-Meteo may take before the last reading stands in. */
const WEATHER_TIMEOUT_MS = 10 * 1000;
/** Days of past rain asked for with the forecast. */
const RAIN_HISTORY_DAYS = 30;

type WeatherMemo = { at: number; data: WeatherData | null; pending: Promise<WeatherData> | null };

/** One memo per server process, on globalThis so the pages and the top bar's
 *  `/api/weather` share it even when the bundler gives each its own copy of
 *  this module. */
function weatherMemo(): WeatherMemo {
  const g = globalThis as typeof globalThis & { __gardenWeather?: WeatherMemo };
  g.__gardenWeather ??= { at: 0, data: null, pending: null };
  return g.__gardenWeather;
}

/**
 * The weather every screen shows: one reading, shared by Today, Weather, the
 * other pages and the top bar's pill, refreshed at most every ten minutes. Two
 * fetches a few minutes apart gave the pill one wind speed and sky and the
 * page below another; now they are the same reading. A failed refresh keeps a
 * reading up to two hours old rather than showing none.
 */
export async function fetchWeather(): Promise<WeatherData> {
  const memo = weatherMemo();
  if (memo.data && Date.now() - memo.at < WEATHER_FRESH_MS) return memo.data;
  memo.pending ??= fetchWeatherNow()
    .then((data) => {
      memo.data = data;
      memo.at = Date.now();
      return data;
    })
    .catch((error) => {
      if (memo.data && Date.now() - memo.at < WEATHER_STALE_MS) return memo.data;
      throw error;
    })
    .finally(() => {
      memo.pending = null;
    });
  return memo.pending;
}

/**
 * Fetch weather data from Open-Meteo API.
 * Returns current conditions, 72-hour hourly forecast, 7-day daily forecast,
 * and 30-day hourly precipitation history.
 */
async function fetchWeatherNow(): Promise<WeatherData> {
  // Current, forecast and the past 30 days' rain in one request, so rain that
  // could not be read is a failed reading and never thirty dry days.
  const forecastUrl = `https://api.open-meteo.com/v1/forecast?latitude=${LOCATION.lat}&longitude=${LOCATION.lon}&current=temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation,weather_code,is_day&hourly=temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation,snowfall,weather_code,is_day&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,wind_speed_10m_max,weather_code,sunrise,sunset&temperature_unit=fahrenheit&wind_speed_unit=mph&precipitation_unit=inch&past_days=${RAIN_HISTORY_DAYS}&forecast_days=7&timezone=${encodeURIComponent(LOCATION.timezone)}`;

  const now = new Date();
  const today = gardenStamp(now).slice(0, 10);

  const forecastRes = await fetch(forecastUrl, { signal: AbortSignal.timeout(WEATHER_TIMEOUT_MS) });

  if (!forecastRes.ok) throw new Error(`Weather forecast fetch failed: ${forecastRes.status}`);

  const forecast = await forecastRes.json();
  // The past days come first, so today is found by its date.
  const hourlyTimes: string[] = forecast.hourly.time;
  const dailyTimes: string[] = forecast.daily.time;
  const firstHour = hourlyTimes.findIndex((t) => t.slice(0, 10) >= today);
  const firstDay = dailyTimes.findIndex((t) => t >= today);
  if (firstHour < 0 || firstDay < 0) throw new Error('Weather forecast ends before today');

  // Parse current conditions
  const current: CurrentConditions = {
    temp: forecast.current.temperature_2m,
    windSpeed: forecast.current.wind_speed_10m,
    humidity: forecast.current.relative_humidity_2m,
    precipitation: forecast.current.precipitation,
    weatherCode: forecast.current.weather_code,
    description: weatherCodeToDescription(forecast.current.weather_code),
    isDay: dayFlag(forecast.current.is_day),
  };

  // Parse hourly forecast (today's midnight on)
  const allHours: HourlyForecast[] = hourlyTimes
    .map((time, i) => ({
      time,
      temp: forecast.hourly.temperature_2m[i],
      windSpeed: forecast.hourly.wind_speed_10m[i],
      humidity: forecast.hourly.relative_humidity_2m[i],
      precipitation: forecast.hourly.precipitation[i],
      snowfall: forecast.hourly.snowfall?.[i] ?? 0,
      weatherCode: forecast.hourly.weather_code[i],
      isDay: dayFlag(forecast.hourly.is_day?.[i]),
    }))
    .slice(firstHour);

  // Parse daily forecast
  const daily: DailyForecast[] = dailyTimes
    .map((date, i) => ({
      date,
      tempHigh: forecast.daily.temperature_2m_max[i],
      tempLow: forecast.daily.temperature_2m_min[i],
      precipSum: forecast.daily.precipitation_sum[i],
      // From the hours, so the day's snow is in the unit its hours are in.
      snowfall: allHours
        .filter((h) => h.time.slice(0, 10) === date)
        .reduce((sum, h) => sum + (h.snowfall ?? 0), 0),
      precipChance: forecast.daily.precipitation_probability_max?.[i] ?? 0,
      windSpeedMax: forecast.daily.wind_speed_10m_max[i],
      weatherCode: forecast.daily.weather_code[i],
      sunrise: forecast.daily.sunrise?.[i],
      sunset: forecast.daily.sunset?.[i],
    }))
    .slice(firstDay);

  // One daylight rule for everything: the garden's own sunrise and sunset on
  // its own clock, so Today, Weather and the spray grid cannot disagree. The
  // forecast's per-hour flag is only the fallback when a day has no sunset.
  const nowStamp: string = forecast.current.time ?? gardenStamp(new Date());
  current.isDay = daylightBetween(nowStamp, nowStamp, daily) ?? current.isDay;
  for (const h of allHours) {
    h.isDay =
      daylightBetween(h.time.slice(0, 16), addMinutes(h.time.slice(0, 16), 60), daily) ?? h.isDay;
  }

  // Rain so far: every hour that is over. The stamps are on the garden's clock,
  // so they are compared with the garden's clock, not parsed on the server's
  // (each hour's amount fell in the hour before its stamp, so the current
  // hour's stamp is the last one over: `rainAhead` counts the hours after it as
  // still to come).
  const nowHour = gardenStamp(now).slice(0, 13);
  const precipHistory = hourlyTimes
    .map((time, i) => ({ time, precipitation: forecast.hourly.precipitation[i] || 0 }))
    .filter((h) => h.time.slice(0, 13) <= nowHour);

  return {
    current,
    hourly: allHours.slice(0, 72),
    hourlyLater: allHours.slice(72),
    daily,
    precipHistory,
  };
}

/** "YYYY-MM-DDTHH:MM" plus `min` minutes, as a clock value (no zone is involved). */
function addMinutes(stamp: string, min: number): string {
  return new Date(Date.parse(stamp + ':00Z') + min * 60000).toISOString().slice(0, 16);
}

/**
 * Is there any daylight between two stamps on the garden's clock, by that
 * day's sunrise and sunset? An hour that holds the sunset is still daylight,
 * so its rating shows. Undefined when the day's sunrise/sunset are not known.
 */
export function daylightBetween(
  from: string,
  to: string,
  daily: DailyForecast[]
): boolean | undefined {
  const day = daily.find((d) => d.date === from.slice(0, 10));
  if (!day?.sunrise || !day.sunset) return undefined;
  const rise = day.sunrise.slice(0, 16);
  const set = day.sunset.slice(0, 16);
  return from === to ? from >= rise && from < set : to > rise && from < set;
}

/**
 * The part of the day, for the greeting: morning until noon, afternoon until
 * the sun is down (or 6 pm if that is not known), evening after.
 */
export function greetingFor(localHour: number, isDay: boolean | undefined): string {
  if (localHour < 12) return 'Good morning';
  if (isDay === false) return 'Good evening';
  return localHour < 18 ? 'Good afternoon' : 'Good evening';
}

/** Open-Meteo's is_day (1 or 0) as a boolean; undefined when it is not there. */
function dayFlag(v: unknown): boolean | undefined {
  return v === 1 || v === 0 ? v === 1 : undefined;
}

/**
 * Rate a specific hour for spray suitability.
 */
export function rateSprayWindow(
  temp: number,
  windSpeed: number,
  hoursUntilRain: number | null
): SprayRating {
  // POOR conditions — any of these disqualifies
  if (windSpeed > SPRAY_RATING.windPoor) return 'POOR';
  if (hoursUntilRain !== null && hoursUntilRain <= SPRAY_RATING.rainHoursPoor) return 'POOR';
  if (temp < SPRAY_RATING.tempMinPoor || temp > SPRAY_RATING.tempMaxPoor) return 'POOR';

  // FAIR conditions
  if (windSpeed > SPRAY_RATING.windFair) return 'FAIR';
  if (hoursUntilRain !== null && hoursUntilRain <= SPRAY_RATING.rainHoursFair) return 'FAIR';
  if (temp < SPRAY_RATING.tempMinFair || temp > SPRAY_RATING.tempMaxFair) return 'FAIR';

  // GOOD conditions
  if (windSpeed > SPRAY_RATING.windGood) return 'GOOD';
  if (hoursUntilRain !== null && hoursUntilRain <= SPRAY_RATING.rainHoursGood) return 'GOOD';
  if (temp < SPRAY_RATING.tempMinGood || temp > SPRAY_RATING.tempMaxGood) return 'GOOD';

  return 'EXCELLENT';
}

/** One spray limit some weather breaks, and where that limit stands. */
type BrokenLimit = { kind: 'cold' | 'heat' | 'wind' | 'rain'; limit: number };

/** Every limit this weather breaks at its own rating's level, by the same
 *  thresholds as `rateSprayWindow`. Empty when it is EXCELLENT. */
function brokenLimits(
  temp: number,
  windSpeed: number,
  hoursUntilRain: number | null
): BrokenLimit[] {
  const rating = rateSprayWindow(temp, windSpeed, hoursUntilRain);
  if (rating === 'EXCELLENT') return [];
  const level =
    rating === 'POOR'
      ? {
          wind: SPRAY_RATING.windPoor,
          rain: SPRAY_RATING.rainHoursPoor,
          lo: SPRAY_RATING.tempMinPoor,
          hi: SPRAY_RATING.tempMaxPoor,
        }
      : rating === 'FAIR'
        ? {
            wind: SPRAY_RATING.windFair,
            rain: SPRAY_RATING.rainHoursFair,
            lo: SPRAY_RATING.tempMinFair,
            hi: SPRAY_RATING.tempMaxFair,
          }
        : {
            wind: SPRAY_RATING.windGood,
            rain: SPRAY_RATING.rainHoursGood,
            lo: SPRAY_RATING.tempMinGood,
            hi: SPRAY_RATING.tempMaxGood,
          };
  const out: BrokenLimit[] = [];
  if (temp < level.lo) out.push({ kind: 'cold', limit: level.lo });
  if (temp > level.hi) out.push({ kind: 'heat', limit: level.hi });
  if (windSpeed > level.wind) out.push({ kind: 'wind', limit: level.wind });
  if (hoursUntilRain !== null && hoursUntilRain <= level.rain)
    out.push({ kind: 'rain', limit: level.rain });
  return out;
}

/**
 * Why a forecast hour is rated below EXCELLENT, in a word or two ("wind",
 * "rain", "below 40°"): every limit it breaks. Empty for an EXCELLENT hour.
 */
export function sprayCauses(
  temp: number,
  windSpeed: number,
  hoursUntilRain: number | null
): string[] {
  return brokenLimits(temp, windSpeed, hoursUntilRain).map(({ kind, limit }) =>
    kind === 'cold' ? `below ${limit}°` : kind === 'heat' ? `above ${limit}°` : kind
  );
}

/**
 * Find the best spray windows in the next 72 hours.
 */
export function findBestSprayWindows(
  hourly: HourlyForecast[],
  maxResults: number = 3,
  now: Date = new Date()
): Array<{
  time: string;
  rating: SprayRating;
  temp: number;
  windSpeed: number;
  hoursUntilRain: number | null;
}> {
  const rated = hourly.map((h, i) => {
    // Find hours until next rain from this point
    let hoursUntilRain: number | null = null;
    for (let j = i + 1; j < hourly.length; j++) {
      if (hourly[j].precipitation > 0.01) {
        hoursUntilRain = j - i;
        break;
      }
    }
    return {
      time: h.time,
      rating: rateSprayWindow(h.temp, h.windSpeed, hoursUntilRain),
      temp: h.temp,
      windSpeed: h.windSpeed,
      hoursUntilRain,
      isDay: h.isDay,
    };
  });

  // Filter to daytime hours (6 AM - 8 PM) and sort by rating
  const ratingOrder: Record<SprayRating, number> = { EXCELLENT: 0, GOOD: 1, FAIR: 2, POOR: 3 };
  // The stamps are on the garden's clock, so the hour is read from the stamp
  // and compared with now on that clock, never parsed on this machine's.
  const nowHour = gardenStamp(now).slice(0, 13);
  return rated
    .filter((w) => {
      // The forecast starts at midnight: skip hours that are already over.
      if (w.time.slice(0, 13) < nowHour) return false;
      if (w.isDay === false) return false;
      const hour = Number(w.time.slice(11, 13));
      return hour >= 6 && hour <= 20;
    })
    .sort((a, b) => ratingOrder[a.rating] - ratingOrder[b.rating])
    .slice(0, maxResults);
}

function clock12(h: number): { n: number; ap: 'am' | 'pm' } {
  return { n: h % 12 === 0 ? 12 : h % 12, ap: h < 12 || h === 24 ? 'am' : 'pm' };
}

/** "6–7 pm" or "11 am–1 pm" for a window from hour `a` to hour `b` (24h clock). */
function hourRange(a: number, b: number): string {
  const x = clock12(a);
  const y = clock12(b);
  return x.ap === y.ap ? `${x.n}–${y.n} ${y.ap}` : `${x.n} ${x.ap}–${y.n} ${y.ap}`;
}

export interface SprayHour {
  date: string; // YYYY-MM-DD on the garden's clock
  hour: number; // 0-23 on the garden's clock
  rating: SprayRating;
  temp: number;
  wind: number;
  /** Dark by the forecast's daylight flag. */
  dark: boolean;
  /** Good to spray: GOOD or EXCELLENT, between 6 am and 9 pm, and in daylight. */
  ok: boolean;
  /** The hour has already started on the garden's clock. */
  over: boolean;
  /** Why it is rated below EXCELLENT (`sprayCauses`). */
  causes: string[];
}

/**
 * Each forecast hour marked good or not by the one rule every spray window uses:
 * a GOOD or EXCELLENT hour between 6 am and 9 pm that is not dark, with `over`
 * for an hour that has already started on the garden's clock. The 3-day grid,
 * the next opening and the forecast's day windows all read this, so they agree.
 */
export function sprayHours(hourly: HourlyForecast[], now: Date = new Date()): SprayHour[] {
  const nowStamp = gardenStamp(now);
  return hourly.map((h, i) => {
    let until: number | null = null;
    for (let j = i + 1; j < hourly.length; j++) {
      if (hourly[j].precipitation > 0.01) {
        until = j - i;
        break;
      }
    }
    const hour = Number(h.time.slice(11, 13));
    const r = rateSprayWindow(h.temp, h.windSpeed, until);
    const dark = h.isDay === false;
    return {
      date: h.time.slice(0, 10),
      hour,
      rating: r,
      temp: h.temp,
      wind: h.windSpeed,
      dark,
      ok: (r === 'GOOD' || r === 'EXCELLENT') && hour >= 6 && hour <= 20 && !dark,
      over: h.time.slice(0, 13) <= nowStamp.slice(0, 13),
      causes: sprayCauses(h.temp, h.windSpeed, until),
    };
  });
}

/** "today", "tomorrow" or "Sat" for a forecast date, on the garden's clock. */
function dayWord(date: string, now: Date): string {
  const today = gardenStamp(now).slice(0, 10);
  const tomorrow = new Date(today + 'T12:00:00Z');
  tomorrow.setUTCDate(tomorrow.getUTCDate() + 1);
  if (date === today) return 'today';
  if (date === tomorrow.toISOString().slice(0, 10)) return 'tomorrow';
  return new Date(date + 'T12:00:00Z').toLocaleDateString('en-US', {
    weekday: 'short',
    timeZone: 'UTC',
  });
}

/** A night at or below this (°F, the unit every forecast here is fetched in) is
 *  a freeze, judged on the whole degree every screen shows: 32.4 is shown as
 *  32°, so it counts. */
const FREEZE_F = 32;
const freezes = (temp: unknown) => typeof temp === 'number' && Math.round(temp) <= FREEZE_F;

/** What to do about a freeze, said the same wherever one is named: cover the
 *  growing crops a frost hurts, by name, and drain the hoses. With none of
 *  them growing there is nothing to cover. */
export function freezeAction(tender: string[]): string {
  if (!tender.length) return 'Drain outdoor hoses.';
  const uniq = [...new Set(tender)];
  const names =
    uniq.length <= 3
      ? uniq.length < 2
        ? uniq.join('')
        : `${uniq.slice(0, -1).join(', ')} and ${uniq.at(-1)}`
      : `${uniq.slice(0, 2).join(', ')} and ${uniq.length - 2} more`;
  return `Cover ${names} and drain hoses.`;
}

/**
 * A freezing night's low in words, the same wherever one is named: what to call
 * the night, its low as the forecast strip shows it, and the end of "A low of
 * 30° …". A low shown as exactly freezing could fall either side of it, so that
 * night is called possible and the sentence says why.
 */
export function freezeWords(low: number): {
  name: string;
  low: string;
  forecast: string;
  borderline: boolean;
} {
  const shown = Math.round(low);
  const borderline = shown === FREEZE_F;
  return {
    borderline,
    name: borderline ? 'Possible freeze' : 'Freeze',
    low: `${shown}°`,
    forecast: borderline ? 'is forecast, right at freezing.' : 'is forecast.',
  };
}

/** One night the forecast says will freeze. */
export interface FreezeNight {
  /** The evening the night starts, YYYY-MM-DD on the garden's clock. */
  night: string;
  /** "tonight", "tomorrow night" or "Thursday night". */
  word: string;
  /** The night's lowest forecast temperature, °F. */
  low: number;
  /** The calendar day (YYYY-MM-DD, garden's clock) that low falls on: the
   *  7-day forecast shows it as that day's low, usually the morning after
   *  the evening the night starts. */
  lowDate: string;
  /** When the low falls, named by that day: "early Sunday, Dec 20" (or
   *  "late Saturday, Dec 19" for an evening low, "early tomorrow"). */
  when: string;
  /** Whether the first freezing hour is within the next 24 hours. */
  within24h: boolean;
}

/** The calendar day `n` days after a YYYY-MM-DD one. */
export const addDay = (date: string, n: number) => {
  const d = new Date(`${date}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
};

/**
 * The nights ahead that freeze, soonest first. An hour before noon belongs to
 * the night that began the evening before, so the cold of 6 am tomorrow is
 * "tonight", and a cold hour still ahead in the small hours is "tonight" too
 * (or "this morning" once the day has begun). The hourly forecast decides the
 * nights it covers (only hours not yet over); a later day's forecast low,
 * which falls near dawn, is the night before it, and without hourly hours
 * today's own low still counts until noon.
 * Today, the off-season lines and anything else that words a freeze read this,
 * so a freeze later today is never named by its weekday.
 */
export function freezeNights(
  hourly: HourlyForecast[],
  daily: DailyForecast[],
  now: Date = new Date()
): FreezeNight[] {
  const nowStamp = gardenStamp(now);
  const today = nowStamp.slice(0, 10);
  const soon = gardenStamp(new Date(now.getTime() + 24 * 3600000));
  const hourNow = Number(nowStamp.slice(11, 13));
  const word = (night: string) =>
    night < today
      ? hourNow < 5
        ? 'tonight'
        : 'this morning'
      : night === today
        ? 'tonight'
        : night === addDay(today, 1)
          ? 'tomorrow night'
          : `${new Date(`${night}T12:00:00Z`).toLocaleDateString('en-US', {
              weekday: 'long',
              timeZone: 'UTC',
            })} night`;
  // The day the low falls on, as the 7-day forecast names that day: a night
  // labelled by its evening put the low of 3 am Sunday under Saturday, whose
  // own forecast low is a warmer number.
  const when = (date: string, early: boolean) => {
    if (date === today) return early ? 'this morning' : 'tonight';
    if (date === addDay(today, 1)) return early ? 'early tomorrow' : 'tomorrow night';
    const day = new Date(`${date}T12:00:00Z`).toLocaleDateString('en-US', {
      weekday: 'long',
      month: 'short',
      day: 'numeric',
      timeZone: 'UTC',
    });
    return `${early ? 'early' : 'late'} ${day}`;
  };
  type Acc = FreezeNight & { lowHour: number };
  const nights = new Map<string, Acc>();
  const lowAt = (n: Acc, temp: number, date: string, hour: number) => {
    n.low = temp;
    n.lowDate = date;
    n.lowHour = hour;
  };
  let lastHourly = '';
  for (const h of hourly) {
    const stamp = h.time.slice(0, 16);
    if (stamp.slice(0, 10) > lastHourly) lastHourly = stamp.slice(0, 10);
    if (stamp.slice(0, 13) < nowStamp.slice(0, 13)) continue;
    if (!freezes(h.temp)) continue;
    const date = stamp.slice(0, 10);
    const hour = Number(stamp.slice(11, 13));
    const night = hour < 12 ? addDay(date, -1) : date;
    const n = nights.get(night);
    if (n) {
      if (h.temp < n.low) lowAt(n, h.temp, date, hour);
    } else {
      nights.set(night, {
        night,
        word: word(night),
        low: h.temp,
        lowDate: date,
        lowHour: hour,
        when: '',
        within24h: stamp <= soon,
      });
    }
  }
  // Past the hourly forecast's last full day, a day's low is the night before
  // it (Open-Meteo's daily low falls near dawn).
  for (const d of daily) {
    if (d.date <= lastHourly || !freezes(d.tempLow)) continue;
    // Today's own low is this morning's, over by noon.
    if (d.date < today || (d.date === today && hourNow >= 12)) continue;
    const night = addDay(d.date, -1);
    const n = nights.get(night);
    if (n) {
      if (d.tempLow < n.low) lowAt(n, d.tempLow, d.date, 6);
    } else {
      nights.set(night, {
        night,
        word: word(night),
        low: d.tempLow,
        lowDate: d.date,
        lowHour: 6,
        when: '',
        // Tonight's low falls before tomorrow's dawn, inside a day from now.
        within24h: night <= today,
      });
    }
  }
  return [...nights.values()]
    .sort((a, b) => a.night.localeCompare(b.night))
    .map(({ lowHour, ...n }) => ({ ...n, when: when(n.lowDate, lowHour < 12) }));
}

/**
 * Rain the forecast still expects over the rest of today and the next `days`
 * days, in inches: today's hours that have not started yet from the hourly
 * forecast, then each later day's forecast total. `by` is the day the running
 * total first reaches `atLeast` ("tomorrow", "Sat"), or null if it never does.
 */
export function rainAhead(
  hourly: HourlyForecast[],
  daily: DailyForecast[],
  now: Date = new Date(),
  { days = 3, atLeast = 0.25 }: { days?: number; atLeast?: number } = {}
): { inches: number; by: string | null } {
  const nowStamp = gardenStamp(now);
  const today = nowStamp.slice(0, 10);
  let total = 0;
  let by: string | null = null;
  for (const h of hourly) {
    if (h.time.slice(0, 10) !== today || h.time.slice(0, 13) <= nowStamp.slice(0, 13)) continue;
    total += Number(h.precipitation) || 0;
  }
  if (total >= atLeast) by = 'today';
  const later = daily.filter((d) => d.date > today).slice(0, days);
  for (const d of later) {
    total += Number(d.precipSum) || 0;
    if (by == null && total >= atLeast) by = dayWord(d.date, now);
  }
  return { inches: Math.round(total * 100) / 100, by };
}

/** Inches of snow that make an inch of water, as Open-Meteo counts it (7 cm of snow is 10 mm). */
const SNOW_TO_WATER = 7;

/**
 * The weather code a forecast day's icon is drawn from. A day's own code is its
 * most severe hour's, so one hour of snow before a day of rain made it a snow
 * day: a day whose water falls mostly as rain is a rain day, and one whose water
 * falls mostly as snow a snow day. Dry days and thunderstorms keep their code.
 */
export function dayIconCode(
  day: Pick<DailyForecast, 'weatherCode' | 'precipSum' | 'snowfall'>
): number {
  const { weatherCode: code, precipSum, snowfall } = day;
  if (snowfall == null || !(precipSum > 0) || code < 51 || code >= 95) return code;
  const mostlySnow = snowfall / SNOW_TO_WATER > precipSum / 2;
  if (mostlySnow) return isSnow(code) ? code : 73;
  return isSnow(code) ? 63 : code;
}

/** A forecast day's snow in words ("1.2″ snow"), or null when none is forecast. */
export function snowText(inches: number | undefined): string | null {
  if (!inches || !(inches > 0)) return null;
  return inches < 0.1 ? 'under 0.1″ snow' : `${inches.toFixed(1)}″ snow`;
}

/** Snow the forecast still expects today, in inches: its hours after the current one. */
export function snowLeftToday(hourly: HourlyForecast[], now: Date = new Date()): number {
  const stamp = gardenStamp(now);
  return hourly
    .filter(
      (h) => h.time.slice(0, 10) === stamp.slice(0, 10) && h.time.slice(0, 13) > stamp.slice(0, 13)
    )
    .reduce((sum, h) => sum + (h.snowfall ?? 0), 0);
}

/**
 * Why a day has no spray window: the causes of its Hold hours still ahead in
 * daylight (6 am to 8 pm), most hours first, e.g. "wind" or "below 40°, wind".
 * A day with no such hour is absent.
 */
export function dayHoldCauses(
  hourly: HourlyForecast[],
  now: Date = new Date()
): Map<string, string> {
  const count = new Map<string, Map<string, number>>();
  for (const h of sprayHours(hourly, now)) {
    if (h.over || h.dark || h.ok || h.hour < 6 || h.hour > 20) continue;
    const m = count.get(h.date) ?? new Map<string, number>();
    for (const c of h.causes) m.set(c, (m.get(c) ?? 0) + 1);
    count.set(h.date, m);
  }
  const out = new Map<string, string>();
  for (const [date, m] of count) {
    const words = [...m].sort((a, b) => b[1] - a[1]).map(([c]) => c);
    if (words.length) out.set(date, words.slice(0, 2).join(', '));
  }
  return out;
}

/** A window shorter than this many hours is offered as a short one. */
export const SHORT_SPRAY_WINDOW_HOURS = 3;

/**
 * The longest stretch of good spray weather still ahead on each forecast day,
 * by the same rule as `nextSprayOpening`: { date → "3–7 pm", hours, first hour }. A day
 * with no good hour left is absent.
 */
export function daySprayWindows(
  hourly: HourlyForecast[],
  now: Date = new Date()
): Map<string, { label: string; hours: number; start: number }> {
  const good = sprayHours(hourly, now);
  const out = new Map<string, { label: string; hours: number; start: number }>();
  let i = 0;
  while (i < good.length) {
    if (!good[i].ok || good[i].over) {
      i++;
      continue;
    }
    let j = i;
    while (
      j + 1 < good.length &&
      good[j + 1].ok &&
      !good[j + 1].over &&
      good[j + 1].date === good[i].date &&
      good[j + 1].hour === good[j].hour + 1
    )
      j++;
    const hours = j - i + 1;
    const prev = out.get(good[i].date);
    if (!prev || hours > prev.hours)
      out.set(good[i].date, {
        label: hourRange(good[i].hour, good[j].hour + 1),
        hours,
        start: good[i].hour,
      });
    i = j + 1;
  }
  return out;
}

type Forecast = Pick<WeatherData, 'current' | 'hourly' | 'hourlyLater' | 'daily'>;

/** When the weather suits a spray that may be done from `on` (`sprayTiming`). */
export type SprayTiming =
  /** The hour under way starts a stretch long enough; it ends at `until` ("5 pm").
   *  `freeze`: tonight's low ("30°") when it freezes and no later day is better. */
  | { kind: 'now'; until: string; freeze: string | null }
  /** The first suitable stretch: its day ("Thu"), its hours and when it starts
   *  ("2 pm"). `notNow`: why the hour under way does not do, or null when the
   *  spray's own time has not come. `freeze`: the low of the night after it when
   *  no later day is known to be clear of one. `nightUnknown`: that night is past the
   *  forecast. */
  | {
      kind: 'later';
      day: string;
      label: string;
      starts: string;
      notNow: string | null;
      freeze: string | null;
      nightUnknown: boolean;
    }
  /** Nothing in the forecast suits it. */
  | { kind: 'none'; notNow: string | null };

/**
 * When the weather first suits a spray that may be done from `on` (YYYY-MM-DD)
 * on: a stretch of good hours that is not a short one, by the rule every spray
 * window uses, over the whole forecast, on a day no freeze follows that night.
 * These are the dormant sprays, and the catalog's oil label says not below
 * freezing, the line `freezeNights` draws. With no such day in the
 * forecast, the first is still named, with its freeze. Null while that day is beyond the
 * forecast. The next spray's line, the conditions card and the top bar's pill
 * all read this, so none of them says "good to spray" while another waits.
 */
export function sprayTiming(
  weather: Forecast,
  on: string,
  now: Date = new Date()
): SprayTiming | null {
  const hours = [...weather.hourly, ...weather.hourlyLater];
  const last = hours.at(-1)?.time.slice(0, 10);
  if (!last || on > last) return null;
  const nowStamp = gardenStamp(now);
  const today = nowStamp.slice(0, 10);
  const nights = new Map(
    freezeNights(hours, weather.daily ?? [], now).map((f) => [f.night, freezeWords(f.low).low])
  );
  let notNow: string | null = null;
  let goodNow: { kind: 'now'; until: string; freeze: string | null } | null = null;
  if (on <= today) {
    const rated = sprayHours(hours, now);
    const at = hours.findIndex((h) => h.time.slice(0, 13) === nowStamp.slice(0, 13));
    const rating = getCurrentSprayRating(weather.current, hours, now);
    const good = (rating === 'GOOD' || rating === 'EXCELLENT') && weather.current.isDay !== false;
    // The hour under way is judged by the conditions now, the ones after it by
    // the forecast.
    let end = at + 1;
    while (at >= 0 && end < rated.length && rated[end].ok && rated[end].date === rated[at].date)
      end++;
    const next = at >= 0 ? rated[end] : undefined;
    if (good && at >= 0 && end - at >= SHORT_SPRAY_WINDOW_HOURS) {
      const freeze = nights.get(today) ?? null;
      goodNow = { kind: 'now', until: hourWord(rated[end - 1].hour + 1), freeze };
      if (!freeze) return goodNow;
      notNow = `a freeze follows tonight (${freeze})`;
    } else if (weather.current.isDay === false) notNow = 'it is dark';
    else if (!good) notNow = currentSprayReason(weather.current, hours, now)?.phrase ?? null;
    else if (next)
      notNow = `${
        next.dark || next.hour > 20
          ? 'it is dark'
          : next.causes
              .map((c) => (c === 'rain' ? 'rain is too close' : c === 'wind' ? 'too windy' : c))
              .join(', ')
      } from ${hourWord(next.hour)}`;
  }
  const days = [...daySprayWindows(hours, now)].filter(
    ([date, w]) => date >= on && w.hours >= SHORT_SPRAY_WINDOW_HOURS
  );
  const thaw = days.find(([date]) => !nights.has(date) && date < last);
  if (!thaw && goodNow) return goodNow;
  const first = thaw ?? days[0];
  if (!first) return { kind: 'none', notNow };
  return {
    kind: 'later',
    day: dayWord(first[0], now),
    label: first[1].label,
    starts: hourWord(first[1].start),
    notNow,
    freeze: nights.get(first[0]) ?? null,
    nightUnknown: !nights.has(first[0]) && first[0] >= last,
  };
}

/** "2 pm" for an hour of the day (0 to 24). */
function hourWord(hour: number): string {
  const c = clock12(hour);
  return `${c.n} ${c.ap}`;
}

/** `sprayTiming` as the sentence beside a job's date, which comes from the
 *  calendar: with a later day, why it is not now. */
export function suitableDayText(
  weather: Forecast,
  on: string,
  now: Date = new Date()
): string | null {
  const t = sprayTiming(weather, on, now);
  if (!t) return null;
  if (t.kind === 'now')
    return `The weather suits it now, until ${t.until}${t.freeze ? `, but a freeze follows tonight (${t.freeze})` : ''}.`;
  const why = t.notNow ? ` Not now: ${t.notNow}.` : '';
  if (t.kind === 'none') return `No suitable day in the forecast yet.${why}`;
  const night = t.freeze
    ? `, but a freeze follows that night (${t.freeze})`
    : t.nightUnknown
      ? ', though the night after it is past the forecast'
      : '';
  return `First suitable day: ${t.day}, ${t.label}${night}.${why}`;
}

/**
 * What a pill about the weather now says in place of "good to spray" when the
 * next spray (`on`) has to wait: "wait until Thu, 2 pm", or `words` null for
 * plain conditions when the forecast holds no such time or a freeze follows it. Null when nothing
 * waits, so the rating is said as it is.
 */
export function sprayWait(
  weather: Forecast,
  on: string,
  now: Date = new Date()
): { words: { badge: string; phrase: string } | null } | null {
  const t = sprayTiming(weather, on, now);
  if (t?.kind === 'now' && !t.freeze) return null;
  if (t?.kind !== 'later' || t.freeze) return { words: null };
  return { words: inWords(`wait until ${t.day === 'today' ? '' : `${t.day}, `}${t.starts}`) };
}

/**
 * The next stretch of good spray weather still ahead, in the words Today and
 * Weather both show: "today 6–7 pm", "tomorrow 8–11 am", "Sat 9 am–1 pm".
 * Good means a GOOD or EXCELLENT daytime hour (6 am to 9 pm) starting after the
 * current one: it is asked only when right now is not good, so the hour under
 * way is never offered as the opening. Null when nothing in the forecast qualifies.
 */
export function nextSprayOpening(
  hourly: HourlyForecast[],
  now: Date = new Date()
): { label: string; start: string; end: string } | null {
  const good = sprayHours(hourly, now);
  const first = good.findIndex((g) => g.ok && !g.over);
  if (first < 0) return null;
  const g0 = good[first];
  let last = first;
  while (
    last + 1 < good.length &&
    good[last + 1].ok &&
    good[last + 1].date === g0.date &&
    good[last + 1].hour === good[last].hour + 1
  )
    last++;
  const endHour = good[last].hour + 1;
  return {
    label: `${dayWord(g0.date, now)} ${hourRange(g0.hour, endHour)}`,
    start: hourly[first].time,
    end: hourly[last].time,
  };
}

/**
 * The next forecast hour that is wet (more than 0.01″) and still ahead, or
 * null when none is. The hourly forecast starts at midnight and each hour's
 * amount is what falls in the hour before its stamp, so an hour whose stamp is
 * not after the current hour is already over: rain at 3 am is not "rain in
 * ~0h" at noon. `ahead` counts forecast hours from the current one, which are
 * real hours even across a clock change, and `hours` is the whole hours from
 * now until the wet hour begins; `start` is when it begins, on the garden's
 * clock, read from the forecast's own stamp.
 */
function nextWetHour(hourly: HourlyForecast[], now: Date): { hours: number; start: string } | null {
  const nowStamp = gardenStamp(now);
  const nowHour = nowStamp.slice(0, 13);
  const minutes = Number(nowStamp.slice(14, 16));
  const current = hourly.findIndex((h) => h.time.slice(0, 13) === nowHour);
  const wallHours = (stamp: string) =>
    Math.round(
      (Date.parse(`${stamp.slice(0, 13)}:00:00Z`) - Date.parse(`${nowHour}:00:00Z`)) / 3600000
    );
  for (let i = 0; i < hourly.length; i++) {
    const h = hourly[i];
    const ahead = current >= 0 ? i - current : wallHours(h.time);
    if (ahead >= 1 && h.precipitation > 0.01) {
      // The wet hour starts `ahead - 1` hours after the current one began,
      // and part of the current hour has gone already.
      return {
        hours: Math.max(0, Math.floor(ahead - 1 - minutes / 60)),
        start: addMinutes(`${h.time.slice(0, 13)}:00`, -60),
      };
    }
  }
  return null;
}

/**
 * Whole hours from now until the next wet forecast hour begins, or null when
 * no hour ahead is wet. 0 means it is due within the hour. Every "how long
 * until rain" from now reads this.
 */
export function hoursUntilRain(hourly: HourlyForecast[], now: Date = new Date()): number | null {
  return nextWetHour(hourly, now)?.hours ?? null;
}

/**
 * The highest forecast temperature (°F) over the next `hours` hours, the current
 * one included, or null with no forecast. From now rather than from midnight, so
 * an evening spray is judged by the afternoon it will meet, not the one it missed.
 */
export function highAhead(
  hourly: HourlyForecast[],
  hours = 24,
  now: Date = new Date()
): number | null {
  const nowHour = gardenStamp(now).slice(0, 13);
  const ahead = hourly.filter((h) => h.time.slice(0, 13) >= nowHour).slice(0, hours);
  return ahead.length > 0 ? Math.max(...ahead.map((h) => h.temp)) : null;
}

/**
 * When the next rain is due, in words: "within the hour", "~5h" inside a day,
 * then the day and the hour it starts ("tomorrow 3 pm", "Sat 9 am"); null when
 * the forecast has no rain ahead.
 */
export function nextRainLabel(hourly: HourlyForecast[], now: Date = new Date()): string | null {
  const wet = nextWetHour(hourly, now);
  if (!wet) return null;
  const n = wet.hours;
  if (n === 0) return 'within the hour';
  if (n < 24) return `~${n}h`;
  const c = clock12(Number(wet.start.slice(11, 13)));
  return `${dayWord(wet.start.slice(0, 10), now)} ${c.n} ${c.ap}`;
}

/**
 * A spray state in plain words, the one place every pill, chip and hint gets
 * them: `badge` for a pill on its own ("Too dark to spray"), `phrase` to sit
 * inside a sentence or after a "·" ("too dark to spray"). Dark outranks the
 * rating: nobody sprays in the dark whatever the wind and temperature say.
 * The words are the 3-day window's legend (Good to spray, Caution, Hold).
 */
export function sprayStateWords(
  rating: SprayRating,
  dark = false
): { badge: string; phrase: string } {
  const phrase = dark
    ? 'too dark to spray'
    : {
        EXCELLENT: 'great to spray',
        GOOD: 'good to spray',
        FAIR: 'spray with caution',
        POOR: 'hold off spraying',
      }[rating];
  return inWords(phrase);
}

/** A phrase as it sits inside a sentence, and as it stands on its own. */
const inWords = (phrase: string) => ({
  badge: phrase[0].toUpperCase() + phrase.slice(1),
  phrase,
});

/**
 * Get current spray-ability rating.
 */
export function getCurrentSprayRating(
  current: CurrentConditions,
  hourly: HourlyForecast[],
  now: Date = new Date()
): SprayRating {
  const until = hoursUntilRain(hourly, now);
  return rateSprayWindow(
    current.temp,
    current.windSpeed,
    until != null && until < 24 ? until : null
  );
}

/**
 * Why right now is not good to spray, with the figures: "wind 11 mph, rain in
 * about 2h", every limit the current rating breaks, in the same two forms as
 * `sprayStateWords`. Null when it is good to spray, and in the dark, which is
 * its own reason. Every screen that says to hold off, or to take care, says
 * this beside it.
 */
export function currentSprayReason(
  current: CurrentConditions,
  hourly: HourlyForecast[],
  now: Date = new Date()
): { badge: string; phrase: string } | null {
  const rating = getCurrentSprayRating(current, hourly, now);
  if (current.isDay === false || rating === 'EXCELLENT' || rating === 'GOOD') return null;
  const until = hoursUntilRain(hourly, now);
  // Whole numbers, as the screens show them, unless that would print the very
  // limit the figure is past ("40° (below 40°)" for 39.6).
  const figure = (n: number, limit: number) => (Math.round(n) === limit ? n : Math.round(n));
  const falling = current.precipitation > 0;
  const why = brokenLimits(current.temp, current.windSpeed, until).flatMap(({ kind, limit }) => {
    if (kind === 'cold') return `${figure(current.temp, limit)}° (below ${limit}°)`;
    if (kind === 'heat') return `${figure(current.temp, limit)}° (above ${limit}°)`;
    if (kind === 'wind') return `wind ${figure(current.windSpeed, limit)}\u00a0mph`;
    if (falling) return [];
    return until === 0 ? 'rain within the hour' : `rain in about ${until}h`;
  });
  if (falling) why.push(isSnow(current.weatherCode) ? 'snowing now' : 'raining now');
  return inWords(why.join(', '));
}

/** Whether a WMO weather code is one of the snow ones. */
const isSnow = (code: number) => (code >= 71 && code <= 77) || code === 85 || code === 86;

function weatherCodeToDescription(code: number): string {
  const descriptions: Record<number, string> = {
    0: 'Clear sky',
    1: 'Mainly clear',
    2: 'Partly cloudy',
    3: 'Overcast',
    45: 'Fog',
    48: 'Depositing rime fog',
    51: 'Light drizzle',
    53: 'Moderate drizzle',
    55: 'Dense drizzle',
    61: 'Slight rain',
    63: 'Moderate rain',
    65: 'Heavy rain',
    66: 'Light freezing rain',
    67: 'Heavy freezing rain',
    71: 'Slight snow',
    73: 'Moderate snow',
    75: 'Heavy snow',
    80: 'Slight rain showers',
    81: 'Moderate rain showers',
    82: 'Violent rain showers',
    85: 'Slight snow showers',
    86: 'Heavy snow showers',
    95: 'Thunderstorm',
    96: 'Thunderstorm with slight hail',
    99: 'Thunderstorm with heavy hail',
  };
  return descriptions[code] || 'Unknown';
}

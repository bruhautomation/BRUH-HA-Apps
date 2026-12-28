import Link from 'next/link';
import {
  SprayCan,
  Gauge,
  Thermometer,
  Wind,
  Flower2,
  TriangleAlert,
  ChevronRight,
  CloudOff,
  Snowflake,
  Sprout,
} from 'lucide-react';
import { freezeAction, freezeWords } from '@/lib/weather';
import type { SprayRating } from '@/lib/weather';
import { RatingPill } from '@/components/status';
import { SeasonJobText } from '@/components/season-job-text';
import type { SeasonJob } from '@/lib/off-season';

type State =
  | 'empty'
  | 'unwatched'
  | 'spray-now'
  | 'hold-weather'
  | 'freeze'
  | 'resting'
  | 'bloom-only'
  | 'upcoming'
  | 'clear';

type Props = {
  rating: SprayRating | null;
  /** Dark out now: no spraying whatever the rating says. */
  dark?: boolean;
  temp: number | null;
  wind: number | null;
  fungDue: string[];
  insDue: string[];
  dueCropIds: number[];
  bloomCrops: string[];
  /** Why it cannot be sprayed right now, as a sentence; null when it can. */
  weatherBlocker: string | null;
  /** The next good spray window, from the one function Weather uses too. */
  nextOpening: string | null;
  weatherUnavailable: boolean;
  upcoming: { cropName: string; type: string; daysLeft: number } | null;
  /** Crops in the garden, those of them in season, and those both in season
   *  and monitored for something: only the last are ever called protected. */
  totalCrops: number;
  growingCrops: number;
  watchedCrops: number;
  phiCount: number;
  /** A freezing night within 24 hours (`freezeNights`) while something is
   *  growing, or null. */
  freeze?: { word: string; low: number } | null;
  /** The growing crops a frost hurts (`frostHurts`). Only these make a freeze
   *  the headline; with none, it is the small note under the headline. */
  frostTender?: string[];
  /** Every crop is dormant or finished for the year. */
  resting?: boolean;
  /** The resting crops' next spray (`nextSprayJob`), else their next other dated job. */
  restingJob?: SeasonJob | null;
  /** When the weather first suits that spray (`suitableDayText`). */
  restingWeather?: string | null;
};

function names(arr: string[]): string {
  if (arr.length === 1) return arr[0];
  if (arr.length === 2) return `${arr[0]} & ${arr[1]}`;
  if (arr.length === 3) return arr.join(', ');
  return `${arr.length} crops`;
}

function dueDate(daysLeft: number): string {
  const d = new Date();
  d.setDate(d.getDate() + daysLeft);
  return d.toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric' });
}

const PALETTE: Record<State, { color: string; eyebrow: string; pulse: boolean }> = {
  empty: { color: 'var(--ink-3)', eyebrow: 'Getting started', pulse: false },
  unwatched: { color: 'var(--ink-3)', eyebrow: 'Not monitored', pulse: false },
  'spray-now': { color: 'var(--terra)', eyebrow: 'Spray today', pulse: true },
  'hold-weather': { color: 'var(--warn)', eyebrow: 'Hold off', pulse: false },
  freeze: { color: 'var(--warn)', eyebrow: 'Frost warning', pulse: false },
  resting: { color: 'var(--ink-3)', eyebrow: 'Off season', pulse: false },
  'bloom-only': { color: 'var(--bloom)', eyebrow: 'Bloom in progress', pulse: false },
  upcoming: { color: 'var(--leaf)', eyebrow: 'On track', pulse: false },
  clear: { color: 'var(--leaf)', eyebrow: 'All clear', pulse: false },
};

export function VerdictHero(props: Props) {
  const {
    rating,
    dark = false,
    temp,
    wind,
    fungDue,
    insDue,
    dueCropIds,
    bloomCrops,
    weatherBlocker,
    nextOpening,
    weatherUnavailable,
    upcoming,
    totalCrops,
    growingCrops,
    watchedCrops,
    phiCount,
    freeze = null,
    frostTender = [],
    resting = false,
    restingJob = null,
    restingWeather = null,
  } = props;
  const freezing = freeze && freezeWords(freeze.low);
  const planHref = dueCropIds.length ? `/tank?crops=${dueCropIds.join(',')}` : '/tank';
  const sprayOk = (rating === 'EXCELLENT' || rating === 'GOOD') && !dark;
  const actionable = fungDue.length > 0 || insDue.length > 0;
  const unwatched = growingCrops - watchedCrops;

  let state: State;
  if (totalCrops === 0) state = 'empty';
  else if (actionable && sprayOk) state = 'spray-now';
  else if (actionable && !sprayOk) state = 'hold-weather';
  // A freeze tonight outranks every calm state while a crop it hurts is
  // growing: "All crops protected" over a crop that needs covering tonight
  // would contradict it. A freeze nothing growing minds is only the note.
  else if (freeze && frostTender.length > 0) state = 'freeze';
  // Nothing growing: "protected" would claim a cover months-old sprays no
  // longer give, and a coverage countdown is no job for a resting crop.
  else if (resting) state = 'resting';
  else if (bloomCrops.length > 0) state = 'bloom-only';
  else if (upcoming && upcoming.daysLeft <= 7) state = 'upcoming';
  // Every growing crop is As needed: nothing is followed, so nothing can be
  // called protected, and nothing will ever come due.
  else if (watchedCrops === 0) state = 'unwatched';
  else state = 'clear';

  const p = PALETTE[state];

  let head = '';
  let sub: React.ReactNode = null;
  let action: React.ReactNode = null;

  if (state === 'empty') {
    head = 'Add your first crop';
    sub = (
      <>Today follows the crops you grow: when they need a spray, and when they are safe to pick.</>
    );
    action = (
      <Link href="/crops" className="btn btn-primary">
        <Sprout className="size-4" /> Open Crops
      </Link>
    );
  } else if (state === 'unwatched') {
    head = 'No crop is monitored';
    sub = (
      <>
        {growingCrops === 1 ? 'Your crop is' : `All ${growingCrops} growing crops are`} set to As
        needed, so no spray ever comes due here. Open a crop and choose <strong>Monitored</strong>{' '}
        to have its cover followed.
      </>
    );
    action = (
      <Link href="/crops" className="btn btn-primary">
        <Sprout className="size-4" /> Open Crops
      </Link>
    );
  } else if (state === 'spray-now') {
    const both = fungDue.length > 0 && insDue.length > 0;
    if (both) {
      head = 'Coverage is due';
      sub = (
        <>
          <strong>{fungDue.length}</strong> need fungicide, <strong>{insDue.length}</strong> need
          insecticide. Conditions are {rating?.toLowerCase()}.
        </>
      );
    } else if (fungDue.length) {
      head = names(fungDue);
      sub = (
        <>
          <strong>Fungicide</strong> coverage has lapsed
          {fungDue.length > 3 ? ` across ${fungDue.length} crops` : ''}. Conditions are{' '}
          {rating?.toLowerCase()} to spray.
        </>
      );
    } else {
      head = names(insDue);
      sub = (
        <>
          <strong>Insecticide</strong> coverage has lapsed
          {insDue.length > 3 ? ` across ${insDue.length} crops` : ''}. Conditions are{' '}
          {rating?.toLowerCase()} to spray.
        </>
      );
    }
    action = (
      <Link href={planHref} className="btn btn-primary">
        <SprayCan className="size-4" /> Plan a spray
      </Link>
    );
  } else if (state === 'hold-weather') {
    const cnt = new Set([...fungDue, ...insDue]).size;
    head = `${cnt} ${cnt === 1 ? 'crop needs' : 'crops need'} spraying`;
    sub = weatherUnavailable ? (
      <>
        <strong>Couldn&apos;t load current weather.</strong> Check wind, temperature, and rain
        timing before you spray.
      </>
    ) : (
      <>
        <strong>{weatherBlocker}</strong>{' '}
        {nextOpening ? `Next opening: ${nextOpening}.` : 'No good window in the next 3 days.'}
      </>
    );
  } else if (state === 'freeze' && freeze && freezing) {
    head = `${freezing.name} ${freeze.word}`;
    sub = (
      <>
        A low of <strong>{freezing.low}</strong> {freezing.forecast} {freezeAction(frostTender)}
      </>
    );
  } else if (state === 'resting') {
    head = 'The garden is resting';
    // The next dated job is named with its day; with none known, nothing is
    // promised about when the next one falls.
    sub = restingJob ? (
      <>
        Every crop is dormant or finished for the year.{' '}
        <SeasonJobText job={restingJob} weather={restingWeather} />
      </>
    ) : (
      <>Every crop is dormant or finished for the year.</>
    );
  } else if (state === 'bloom-only') {
    head = `${names(bloomCrops)} in bloom`;
    sub = (
      <>
        No insecticide until petal fall — pollinators are visiting.
        {watchedCrops > 0 && ' Nothing else you monitor is due.'}
      </>
    );
  } else if (state === 'upcoming' && upcoming) {
    head = `${upcoming.type[0].toUpperCase()}${upcoming.type.slice(1)} for ${upcoming.cropName}`;
    sub = (
      <>
        Due in{' '}
        <strong>
          {upcoming.daysLeft} {upcoming.daysLeft === 1 ? 'day' : 'days'}
        </strong>{' '}
        · {dueDate(upcoming.daysLeft)}. Everything else is green.
      </>
    );
  } else {
    head = unwatched > 0 ? 'Monitored crops are protected' : 'All crops protected';
    sub = (
      <>
        Nothing due this week. Check back tomorrow.
        {unwatched > 0 &&
          ` ${unwatched} ${unwatched === 1 ? 'crop is' : 'crops are'} set to As needed and not followed here.`}
      </>
    );
  }

  return (
    <div
      className="verdict accent-card rise"
      style={{ ['--ac' as string]: p.color, ['--vc' as string]: p.color }}
    >
      <div className="v-eyebrow">
        <span className={`v-dot${p.pulse ? ' pulse' : ''}`}>
          <i className="ping" />
          <i />
        </span>
        {p.eyebrow}
      </div>
      <h2 className="v-head">{head}</h2>
      <div className="v-sub">{sub}</div>

      {(action || state === 'bloom-only') && (
        <div className="v-actions">
          {action}
          {state === 'bloom-only' && (
            <span className="v-metaitem" style={{ color: 'var(--bloom)' }}>
              <Flower2 className="size-4" /> Pollinators active
            </span>
          )}
        </div>
      )}

      <div className="v-meta">
        {weatherUnavailable && (
          <span className="v-metaitem" style={{ color: 'var(--warn)' }}>
            <CloudOff className="size-4" /> Weather unavailable, rain not counted
          </span>
        )}
        {freeze && freezing && state !== 'freeze' && (
          <span className="v-metaitem" style={{ color: 'var(--warn)', fontWeight: 600 }}>
            <Snowflake className="size-4" /> {freezing.name} {freeze.word} · {freezing.low}
          </span>
        )}
        {rating && actionable && (
          <span className="v-metaitem">
            <Gauge className="size-4 text-ink-3" />
            <RatingPill rating={rating} size="sm" dark={dark} />
          </span>
        )}
        {temp != null && (
          <span className="v-metaitem">
            <Thermometer className="size-4 text-ink-3" />
            <b>{Math.round(temp)}°</b>
          </span>
        )}
        {wind != null && (
          <span className="v-metaitem">
            <Wind className="size-4 text-ink-3" />
            <b>{Math.round(wind)} mph</b>
          </span>
        )}
        {phiCount > 0 && (
          <Link
            href="/harvest"
            className="v-metaitem"
            style={{ marginLeft: 'auto', color: 'var(--danger)', fontWeight: 600 }}
            title="Pre-harvest interval — sprayed too recently to harvest safely"
            aria-label={`${phiCount} crops under a pre-harvest interval — not safe to harvest yet`}
          >
            <TriangleAlert className="size-4" /> {phiCount} under PHI{' '}
            <ChevronRight className="size-3.5" />
          </Link>
        )}
      </div>
    </div>
  );
}

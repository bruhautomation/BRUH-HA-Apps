import type { PhenologicalStage } from '@/lib/database.types';
import { addDay, freezeAction, freezeWords, type FreezeNight } from '@/lib/weather';
import { gardenStamp } from '@/lib/garden-clock';
import { nextWake } from '@/lib/phenology';
import { needsCoverageNow } from '@/lib/coverage-season';
import { finishedForYear } from '@/lib/crop-season-state';
import {
  STAGES_BY_GROUP,
  DEFAULT_STAGES,
  stageForCrops,
  type JobNeed,
  type StageInfo,
} from '@/lib/growth-stages';
import type { LastPickDay } from '@/lib/last-pick';
import { stageLabel } from '@/lib/stage-color';

/** A resting crop group's dated job, as Today's headline names it. It starts on
 *  `on` (YYYY-MM-DD on the garden's clock, `from` in words: "Jan 23"),
 *  `daysAway` from today: zero or less once its weeks before spring have begun,
 *  which is `open` (optional work now). `spray`: done with the sprayer. */
export type SeasonJob = {
  names: string;
  does: string;
  spray: boolean;
  open: boolean;
  on: string;
  from: string;
  daysAway: number;
};

/** A sprayer job, with the ids of the crops it names. */
export type SprayJob = SeasonJob & { cropIds: number[] };

/** A crop at rest: what its dated jobs are worked out from. `finished`: an
 *  annual, of which nothing comes back (`finishedForYear`). */
export type RestingCrop = {
  id: number;
  name: string;
  groupName: string | null;
  stage: PhenologicalStage;
  finished: boolean;
};

/** One line of Today's off-season section: a headline, why, and where it leads.
 *  `job` is the line's dated job, when the stage has one and a spring to
 *  count it from. */
export type SeasonLine = {
  key: string;
  title: string;
  detail: string;
  href: string;
  job?: SeasonJob;
  /** What the job needs and the stock lacks, with the products to buy for it. */
  buy?: BuyLine[];
};

/** "To buy for dormant oil": the catalog's products labeled for the crop. */
export type BuyLine = { kind: string; products: Array<{ id: number; brand: string }> };

/** "Oct 18" for a YYYY-MM-DD date (a calendar day, so no clock shift). */
function dayLabel(date: string): string {
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  }).format(new Date(`${date.slice(0, 10)}T12:00:00Z`));
}

/** An active ingredient as a stock check reads it: its id and FRAC/IRAC group. */
export type StockIngredient = { id: number; frac_irac_hrac_group: string | null };

/** A product with some left. `unsureSince`: the day of a spray its level does
 *  not account for (`levelNotUpdated`), else null. */
export type OnHand = { ingredients: StockIngredient[]; unsureSince: string | null };

/** Whether a product with these ingredients is the kind `need` names. */
function meets(need: JobNeed, ingredients: StockIngredient[]): boolean {
  return ingredients.some(
    (i) =>
      (need.ingredientIds ?? []).includes(i.id) ||
      (need.group != null &&
        (i.frac_irac_hrac_group ?? '')
          .split('+')
          .map((g) => g.trim())
          .includes(need.group))
  );
}

/** A product of the catalog, as a job it could be bought for reads it. */
export type CatalogProduct = {
  id: number;
  brand: string;
  ingredients: StockIngredient[];
  /** The crop groups its label covers. */
  groupNames: string[];
};

const lower = (l: string) => l[0].toLowerCase() + l.slice(1);

/** The catalog products that would do for a need the shelf does not meet, by
 *  their label for this crop group. */
function wanted(need: JobNeed, groupName: string | null, catalog: CatalogProduct[]): BuyLine {
  return {
    kind: lower(need.label),
    products: catalog
      .filter((p) => groupName && p.groupNames.includes(groupName) && meets(need, p.ingredients))
      .map(({ id, brand }) => ({ id, brand }))
      .sort((a, b) => a.brand.localeCompare(b.brand))
      .slice(0, 2),
  };
}

/**
 * What the shelf holds for a job, from Your stock: "Copper in stock · no
 * dormant oil", with what would do for what is missing. A kind whose every
 * product has a level not updated since a spray says so. Empty when the job
 * names no products or the stock is unknown.
 */
function stockFor(
  needs: JobNeed[] | undefined,
  onHand: OnHand[] | null,
  groupName: string | null,
  catalog: CatalogProduct[] | null
): { text: string; buy: BuyLine[] } {
  if (!needs?.length || !onHand) return { text: '', buy: [] };
  const has = needs.filter((n) => onHand.some((p) => meets(n, p.ingredients)));
  const lacks = needs.filter((n) => !has.includes(n));
  const parts: string[] = [];
  if (has.length)
    parts.push(`${has.map((n, i) => (i ? lower(n.label) : n.label)).join(' and ')} in stock`);
  if (lacks.length)
    parts.push(
      `no ${lacks.map((n) => lower(n.label)).join(' or ')}${has.length ? '' : ' in stock'}`
    );
  const text = parts.join(' · ');
  const unsure = has.flatMap((n) => {
    const days = onHand.filter((p) => meets(n, p.ingredients)).map((p) => p.unsureSince);
    const last = days.includes(null) ? null : days.sort().at(-1);
    return last ? [`${n.label}: level not updated since ${dayLabel(last)}.`] : [];
  });
  const buy = catalog ? lacks.map((n) => wanted(n, groupName, catalog)) : [];
  const none = buy
    .filter((b) => !b.products.length)
    .map(
      (b) =>
        `The catalog has no ${b.kind} labeled for ${groupName ? groupName.toLowerCase() : 'this crop'}.`
    );
  return {
    text: [text[0].toUpperCase() + text.slice(1) + '.', ...unsure, ...none].join(' '),
    buy: buy.filter((b) => b.products.length),
  };
}

/** A resting stage's guide entry, the spring it waits for ("Bud Break",
 *  "Feb 3") and its dated job said against that spring: open in the weeks
 *  before it, otherwise the day it starts. With no spring date to count
 *  from, the job is left out rather than said undated. Null when the stage
 *  is not in the group's guide. Today's rows, the Weather page and the Crops
 *  list all read it, so they cannot date one spring two ways. `cropNames`:
 *  the crops it is said for, in whose own words (`stageForCrops`). */
export function restingPlan(
  groupName: string | null,
  stage: PhenologicalStage,
  now: Date,
  cropNames: string[] = []
): {
  info: StageInfo;
  wake: { label: string; on: string; daysAway: number } | null;
  job: Omit<SeasonJob, 'names'> | null;
} | null {
  const stages = (groupName && STAGES_BY_GROUP[groupName]) || DEFAULT_STAGES;
  const found = stages.find((s) => s.stage === stage);
  if (!found) return null;
  const info = stageForCrops(found, cropNames);
  const next = nextWake(groupName, now);
  const inDays = (n: number) => addDay(gardenStamp(now).slice(0, 10), n);
  const nextInfo = next ? stages.find((s) => s.stage === next.stage) : null;
  const wake =
    next && nextInfo
      ? {
          label: nextInfo.label,
          on: dayLabel(inDays(next.daysAway)),
          daysAway: next.daysAway,
        }
      : null;
  let job: Omit<SeasonJob, 'names'> | null = null;
  if (info.job && wake) {
    const daysAway = wake.daysAway - info.job.weeksBeforeWake * 7;
    const on = inDays(daysAway);
    job = {
      does: info.job.does,
      spray: info.job.spray === true,
      open: daysAway <= 0,
      on,
      from: dayLabel(on),
      daysAway,
    };
  }
  return { info, wake, job };
}

/** The crops at rest today, given each crop's stages (`cropStages`). Today,
 *  Weather and the Spray page all take their dated jobs from this list. */
export function restingCrops(
  crops: Array<{
    crop: { id: number; name: string; crop_group_id: number | null };
    stages: Array<{ stage: PhenologicalStage }>;
  }>,
  cropGroups: Array<{ id: number; name: string }>
): RestingCrop[] {
  return crops.flatMap(({ crop, stages }) => {
    if (!stages.length || needsCoverageNow(stages)) return [];
    const { id, name } = crop;
    const groupName = cropGroups.find((g) => g.id === crop.crop_group_id)?.name ?? null;
    const finished = finishedForYear({ name, groupName, stages: stages.map((s) => s.stage) });
    return [{ id, name, groupName, stage: stages[0].stage, finished }];
  });
}

/**
 * Every sprayer job among the resting crops, the one that starts (or started)
 * first in front, each with the crops it is for ("Apples and Pears"). A job
 * stays open until its crops wake, for weeks, so the first is often one already
 * open and the next to start is behind it.
 */
export function sprayJobs(crops: RestingCrop[], now: Date): SprayJob[] {
  const byJob = new Map<string, { job: Omit<SeasonJob, 'names'>; crops: RestingCrop[] }>();
  for (const c of crops) {
    const job = restingPlan(c.groupName, c.stage, now)?.job;
    if (!job?.spray) continue;
    const key = `${job.does}|${job.on}`;
    const e = byJob.get(key) ?? { job, crops: [] };
    e.crops.push(c);
    byJob.set(key, e);
  }
  // Said in the crops' own words (Cherries are not told to spray for peach
  // leaf curl), the group's where those differ among them.
  for (const e of byJob.values()) {
    const c = e.crops[0];
    const own = restingPlan(
      c.groupName,
      c.stage,
      now,
      e.crops.map((x) => x.name)
    )?.job;
    if (own) e.job = own;
  }
  // Every crop named: the places that show these have the room Today's rows do not.
  const all = (names: string[]) =>
    names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`;
  return [...byJob.values()]
    .map((e) => ({
      ...e.job,
      names: all(e.crops.map((c) => c.name)),
      cropIds: e.crops.map((c) => c.id),
    }))
    .sort((a, b) => a.daysAway - b.daysAway);
}

/** The first of `sprayJobs`, the one Today's headline and the Weather page
 *  name. Null when no resting crop has a dated spray job. */
export function nextSprayJob(crops: RestingCrop[], now: Date): SeasonJob | null {
  return sprayJobs(crops, now)[0] ?? null;
}

function list(names: string[]): string {
  const uniq = [...new Set(names)];
  if (uniq.length <= 2) return uniq.join(' and ');
  return `${uniq.slice(0, 2).join(', ')} and ${uniq.length - 2} more`;
}

/**
 * What Today says while nothing is growing, from what the app already holds:
 * the season's typical task for each resting crop group (the stage guide's
 * own words) with when it wakes, then the freezing nights ahead in one line,
 * the last spray and the last pick. Each line is left out when its data is
 * not there.
 */
export function offSeasonLines(input: {
  now: Date;
  crops: RestingCrop[];
  /** `freezeNights`' answer, soonest first: every freezing night ahead. */
  freezes: FreezeNight[];
  /** `lastSprayDay`'s answer: the same sentence the Home Assistant card shows. */
  lastSpray: { date: string; summary: string; thisYear: number; thisYearText: string } | null;
  /** `lastPickDay`'s answer: every pick of the last day anything was picked. */
  lastPick: LastPickDay | null;
  /** Your stock: each product with some left, or null when the inventory could
   *  not be read (the row then says nothing). */
  onHand?: OnHand[] | null;
  /** The Catalog's products, to name one for what the stock lacks. */
  catalog?: CatalogProduct[] | null;
}): SeasonLine[] {
  const { now, crops, freezes, lastSpray, lastPick } = input;
  const onHand = input.onHand ?? null;
  const out: SeasonLine[] = [];

  // One line per crop group and stage.
  const groups = new Map<
    string,
    { groupName: string | null; stage: PhenologicalStage; resting: string[]; finished: string[] }
  >();
  for (const c of crops) {
    const key = `${c.groupName ?? ''}|${c.stage}`;
    const g = groups.get(key) ?? {
      groupName: c.groupName,
      stage: c.stage,
      resting: [],
      finished: [],
    };
    (c.finished ? g.finished : g.resting).push(c.name);
    groups.set(key, g);
  }
  // Two lines are shown, and which two is decided by when their work falls: the
  // jobs that start first, then the groups with none. Cut in the crops' own
  // order, the soonest job could be the one left out.
  const NO_JOB = Number.MAX_SAFE_INTEGER;
  const rows = [...groups]
    .flatMap(([key, g]) => {
      // In the row's crops' own words (no peach leaf curl for Cherries).
      const plan = restingPlan(g.groupName, g.stage, now, [...g.resting, ...g.finished]);
      return plan ? [{ key, g, ...plan }] : [];
    })
    .sort((a, b) => (a.job?.daysAway ?? NO_JOB) - (b.job?.daysAway ?? NO_JOB))
    .slice(0, 2);
  for (const { key, g, info, wake, job } of rows) {
    // The stage's dated job leads the row ("Jan 23: spray dormant oil and
    // copper"), because it is what the row is for.
    const doesText = job ? job.does[0].toLowerCase() + job.does.slice(1) : '';
    const jobOpen = job?.open ?? false;
    const jobText = !job
      ? ''
      : job.open
        ? `Now: ${doesText}, before ${wake!.label} around ${wake!.on}.`
        : `${job.from}: ${doesText}.`;
    const stock = job
      ? stockFor(info.job?.needs, onHand, g.groupName, input.catalog ?? null)
      : { text: '', buy: [] };
    // Then each crop's state, said once, in the Crops list's word for it: the
    // resting ones with the spring they wait for (unless the job just named
    // it), then any annual finished for the year. A row that mixes the two
    // says whose each one is, one sentence per state, never woven together.
    // The stage guide's description is left to the Crops page: it restated
    // the state ("Perennial herbs dormant.") and buried the job.
    // An annual finished for the year is what a dated job starts again (the
    // resting stage of an annual group is its pre-plant), so under a job it
    // is not also called finished: "start basil" beside "basil: finished".
    const finished = job ? [] : g.finished;
    const until = wake && !jobOpen ? ` until ${wake.label} around ${wake.on}` : '';
    const mixed = g.resting.length > 0 && g.finished.length > 0;
    const state = (names: string[], word: string) =>
      mixed ? `${list(names)}: ${word[0].toLowerCase()}${word.slice(1)}.` : `${word}.`;
    const detail = [
      jobText,
      stock.text,
      g.resting.length ? state(g.resting, `${stageLabel(g.stage)}${until}`) : '',
      finished.length ? state(finished, 'Finished for the year') : '',
    ];
    const names = list([...g.resting, ...g.finished]);
    out.push({
      key: `task-${key}`,
      title: names,
      detail: detail.filter(Boolean).join(' '),
      href: '/crops',
      ...(job ? { job: { names, ...job } } : {}),
      ...(stock.buy.length ? { buy: stock.buy } : {}),
    });
  }

  // Every freezing night ahead in one line, after the season's jobs: with
  // nothing growing there is nothing a frost can hurt, so it is a reminder
  // about the hoses, not a warning. One night is named by the day its low
  // falls on ("early Sunday, Dec 20"), so its number is that day's low on the
  // 7-day forecast; several are counted from the first, with the coldest.
  const [first] = freezes;
  if (first) {
    const coldest = [...freezes].sort((a, b) => a.low - b.low)[0];
    const words = freezeWords(coldest.low);
    const near = words.borderline;
    const title =
      freezes.length === 1
        ? `${words.name} ${first.when}`
        : `${freezes.length} ${near ? 'nights near freezing' : 'freezing nights'} from ${first.word}`;
    const low =
      freezes.length === 1
        ? `A low of ${words.low}${near ? ', right at freezing' : ''}.`
        : `Coldest ${words.low} ${coldest.when}.`;
    out.push({
      key: 'freeze',
      title,
      detail: `${low} ${freezeAction([])}`,
      href: '/weather',
    });
  }

  if (lastSpray) {
    out.push({
      key: 'spray',
      title: `Last spray · ${dayLabel(lastSpray.date)}`,
      detail: `${lastSpray.summary}.${lastSpray.thisYear ? ` ${lastSpray.thisYearText}.` : ''}`,
      href: '/history',
    });
  }

  if (lastPick) {
    out.push({
      key: 'pick',
      title: `Last pick · ${dayLabel(lastPick.day)}`,
      detail: `${lastPick.summary}.`,
      href: '/harvest',
    });
  }

  return out;
}

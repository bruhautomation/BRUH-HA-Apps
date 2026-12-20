import type { PhenologicalStage } from '@/lib/database.types';
import { FREEZE_ACTION, type FreezeNight } from '@/lib/weather';
import { nextWake } from '@/lib/phenology';
import { STAGES_BY_GROUP, DEFAULT_STAGES, type JobNeed } from '@/lib/growth-stages';
import type { LastPickDay } from '@/lib/last-pick';
import { LOCATION } from '@/config/thresholds';
import { stageLabel } from '@/lib/stage-color';

/** A resting crop group's dated job, as Today's headline names it: `open`
 *  when its weeks before spring have begun (optional work now), otherwise
 *  `from` is the day it starts ("Jan 23"), `daysAway` from today. */
export type SeasonJob = {
  names: string;
  does: string;
  open: boolean;
  from: string;
  daysAway: number;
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
};

/** The job Today's headline names while the garden rests: one already open,
 *  else the one that starts soonest. Null when no line has a dated job. */
export function headlineJob(lines: SeasonLine[]): SeasonJob | null {
  const jobs = lines.flatMap((l) => (l.job ? [l.job] : []));
  return jobs.find((j) => j.open) ?? [...jobs].sort((a, b) => a.daysAway - b.daysAway)[0] ?? null;
}

const MONTH_DAY = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric' });

/** "Oct 18" for a YYYY-MM-DD date (a calendar day, so no clock shift). */
function dayLabel(date: string): string {
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  }).format(new Date(`${date.slice(0, 10)}T12:00:00Z`));
}

/** "Oct 18" for a timestamp, on the garden's clock. */
function stampLabel(stamp: string): string {
  const t = Date.parse(stamp.includes('T') ? stamp : stamp.replace(' ', 'T') + 'Z');
  if (!Number.isFinite(t)) return dayLabel(stamp);
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    timeZone: LOCATION.timezone,
  }).format(new Date(t));
}

/** An active ingredient as a stock check reads it: its id and FRAC/IRAC group. */
export type StockIngredient = { id: number; frac_irac_hrac_group: string | null };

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

/**
 * What the shelf holds for a job, from Your stock: "Copper in stock · no
 * dormant oil". Empty when the job names no products or the stock is unknown.
 */
function stockText(needs: JobNeed[] | undefined, onHand: StockIngredient[][] | null): string {
  if (!needs?.length || !onHand) return '';
  const has = needs.filter((n) => onHand.some((ings) => meets(n, ings)));
  const lacks = needs.filter((n) => !has.includes(n));
  const lower = (l: string) => l[0].toLowerCase() + l.slice(1);
  const parts: string[] = [];
  if (has.length)
    parts.push(`${has.map((n, i) => (i ? lower(n.label) : n.label)).join(' and ')} in stock`);
  if (lacks.length)
    parts.push(
      `no ${lacks.map((n) => lower(n.label)).join(' or ')}${has.length ? '' : ' in stock'}`
    );
  const text = parts.join(' · ');
  return text[0].toUpperCase() + text.slice(1) + '.';
}

function list(names: string[]): string {
  const uniq = [...new Set(names)];
  if (uniq.length <= 2) return uniq.join(' and ');
  return `${uniq.slice(0, 2).join(', ')} and ${uniq.length - 2} more`;
}

/**
 * What Today says while nothing is growing, from what the app already holds:
 * a freeze in the forecast, the season's typical task for each resting crop
 * group (the stage guide's own words) with when it wakes, the last spray and
 * the last pick. Each line is left out when its data is not there.
 */
export function offSeasonLines(input: {
  now: Date;
  /** `finished`: an annual at rest (`finishedForYear`), as the Crops list says it. */
  crops: Array<{
    name: string;
    groupName: string | null;
    stage: PhenologicalStage;
    finished?: boolean;
  }>;
  /** `freezeNights`' answer, less any night Today's headline already names. */
  freezes: FreezeNight[];
  /** `lastSprayDay`'s answer: the same sentence the Home Assistant card shows. */
  lastSpray: { date: string; summary: string; thisYear: number; thisYearText: string } | null;
  /** `lastPickDay`'s answer: every pick of the last day anything was picked. */
  lastPick: LastPickDay | null;
  /** Your stock: the active ingredients of each product with some left, or
   *  null when the inventory could not be read (the row then says nothing). */
  onHand?: StockIngredient[][] | null;
}): SeasonLine[] {
  const { now, crops, freezes, lastSpray, lastPick } = input;
  const onHand = input.onHand ?? null;
  const out: SeasonLine[] = [];

  // The coldest freezing night ahead, named by the day its low falls on
  // ("early Sunday, Dec 20"), so its number is that day's low on the 7-day
  // forecast rather than the warmer one of the evening before.
  const cold = [...freezes].sort((a, b) => a.low - b.low)[0];
  if (cold) {
    out.push({
      key: 'freeze',
      title: `Freeze ${cold.when}`,
      detail: `A low of ${Math.round(cold.low)}° is forecast. ${FREEZE_ACTION}`,
      href: '/weather',
    });
  }

  // One line per crop group and stage, in the order the crops are listed.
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
  for (const [key, g] of [...groups].slice(0, 2)) {
    const stages = (g.groupName && STAGES_BY_GROUP[g.groupName]) || DEFAULT_STAGES;
    const info = stages.find((s) => s.stage === g.stage);
    if (!info) continue;
    const wake = nextWake(g.groupName, now);
    const wakeInfo = wake ? stages.find((s) => s.stage === wake.stage) : null;
    const wakeOn =
      wake && wakeInfo
        ? MONTH_DAY.format(new Date(now.getTime() + wake.daysAway * 86400000))
        : null;
    // The stage's dated job, said against this group's own spring: open now
    // in the weeks before it, otherwise the day it starts. With no spring
    // date to count from, the job is left out rather than said undated. It
    // leads the row ("Jan 23: spray dormant oil and copper"), because it is
    // what the row is for.
    const doesText = info.job ? info.job.does[0].toLowerCase() + info.job.does.slice(1) : '';
    let jobText = '';
    let jobOpen = false;
    let job: Omit<SeasonJob, 'names'> | null = null;
    if (info.job && wake && wakeInfo && wakeOn) {
      const lead = info.job.weeksBeforeWake * 7;
      if (lead > 0 && wake.daysAway <= lead) {
        jobOpen = true;
        jobText = `Now: ${doesText}, before ${wakeInfo.label} around ${wakeOn}.`;
        job = { does: info.job.does, open: true, from: '', daysAway: 0 };
      } else {
        const daysAway = wake.daysAway - lead;
        const from = MONTH_DAY.format(new Date(now.getTime() + daysAway * 86400000));
        jobText = `${from}: ${doesText}.`;
        job = { does: info.job.does, open: false, from, daysAway };
      }
    }
    const stock = job ? stockText(info.job?.needs, onHand) : '';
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
    const until = wakeInfo && wakeOn && !jobOpen ? ` until ${wakeInfo.label} around ${wakeOn}` : '';
    const mixed = g.resting.length > 0 && g.finished.length > 0;
    const state = (names: string[], word: string) =>
      mixed ? `${list(names)}: ${word[0].toLowerCase()}${word.slice(1)}.` : `${word}.`;
    const detail = [
      jobText,
      stock,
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
      title: `Last pick · ${stampLabel(lastPick.at)}`,
      detail: `${lastPick.summary}.`,
      href: '/harvest',
    });
  }

  return out;
}

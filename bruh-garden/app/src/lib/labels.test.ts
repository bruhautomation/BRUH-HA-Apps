import { describe, expect, it } from 'vitest';
import { resprayText } from '@/config/label-respray';
import { usedNotStocked } from '@/lib/log-spray';
import { activeCount, groupsText, isCombination } from '@/lib/resistance-groups';
import { dayIconCode, snowText, sprayWait, suitableDayText } from '@/lib/weather';

describe('what a product and a day are said to be', () => {
  it('names every group of a mix once, whichever way it is stored', () => {
    const ai = (type: string, group: string | null) =>
      ({ type, frac_irac_hrac_group: group }) as never;
    expect(groupsText([ai('insecticide', '3A'), ai('fungicide', '11 + 7')])).toBe(
      'IRAC 3A + FRAC 11 + FRAC 7'
    );
    expect(groupsText([ai('fungicide', '3'), ai('fungicide', '3')])).toBe('FRAC 3');
    expect(groupsText([ai('fungicide', null)])).toBeNull();
    // Records that mix kinds name the list where it changes.
    expect(groupsText([ai('fungicide', '3A + FRAC 7 + 11')])).toBe('IRAC 3A + FRAC 7 + FRAC 11');
    expect(groupsText([ai('herbicide', '2 + 2')])).toBe('HRAC 2');
  });

  it('counts the actives held as one record', () => {
    const named = (...names: string[]) => names.map((name) => ({ name }));
    expect(isCombination(named('Rimsulfuron + Metsulfuron-methyl'))).toBe(true);
    expect(isCombination(named('Captan', 'Malathion'))).toBe(true);
    expect(isCombination(named('Glyphosate'))).toBe(false);
    expect(activeCount(named('6-BA + GA4+7'))).toBe(2);
    expect(activeCount(named('Pyraclostrobin + Boscalid', 'Lambda-cyhalothrin'))).toBe(3);
  });

  it('says "not on label" only for a label that was read', () => {
    const p = (id: number, d: number | null) =>
      resprayText({ id, cover_spray_interval_days: d } as never);
    expect(p(250, null)).toMatchObject({
      known: false,
      text: expect.stringMatching(/not on label/),
    });
    expect(p(99999, null)).toMatchObject({
      known: false,
      text: expect.stringMatching(/check the label/),
    });
    expect(p(99999, 9).known).toBe(true);
  });

  it('draws a day from what most of its water falls as', () => {
    const icon = (weatherCode: number, precipSum: number, snowfall?: number) =>
      dayIconCode({ weatherCode, precipSum, snowfall });
    expect(icon(73, 1, 0.3)).toBe(63); // an hour of snow, then rain
    expect(icon(75, 0.5, 3.4)).toBe(75); // all snow
    expect(icon(61, 0.5, 3)).toBe(73); // mostly snow under a rain code
    expect(icon(2, 0, 0)).toBe(2);
    expect(icon(95, 1, 0.2)).toBe(95);
    expect(icon(73, 1)).toBe(73); // no snowfall figure: the code stands
    expect(snowText(0)).toBeNull();
    expect(snowText(0.04)).toBe('under 0.1″ snow');
  });

  it('lists what this year sprayed that stock does not hold', () => {
    const events = [
      { id: 1, date: '2025-08-01' },
      { id: 2, date: '2026-04-02' },
      { id: 3, date: '2026-06-09' },
      { id: 4, date: '2026-12-01' },
    ];
    const used = [1, 2, 3, 4].flatMap((id) => [
      { spray_event_id: id, product_id: 7 },
      { spray_event_id: id, product_id: 8 },
    ]);
    expect(usedNotStocked([{ product_id: 8 }], events, used, '2026-07-15')).toEqual([
      { productId: 7, day: '2026-06-09', eventId: 3, sprays: 2 },
    ]);
    expect(usedNotStocked([], [events[0]], used, '2026-07-15')).toEqual([]);
  });

  it('never leaves the next spray good now while its day is later', () => {
    // Noon in New York on a Wednesday; hours are mild unless `bad` says so.
    const now = new Date('2026-07-15T16:00:00Z');
    const weather = (bad: (day: number, hour: number) => object) => {
      const hourly = Array.from({ length: 96 }, (_, i) => {
        const [day, hour] = [15 + Math.floor(i / 24), i % 24];
        return {
          time: `2026-07-${day}T${String(hour).padStart(2, '0')}:00`,
          temp: 65,
          windSpeed: 3,
          humidity: 50,
          precipitation: 0,
          weatherCode: 1,
          isDay: hour >= 6 && hour < 20,
          ...bad(day, hour),
        };
      });
      const current = { ...hourly[12], description: 'Clear' };
      return { current, hourly: hourly.slice(0, 72), hourlyLater: hourly.slice(72) } as never;
    };
    const say = (w: never, on = '2026-07-15') => [
      suitableDayText(w, on, now),
      sprayWait(w, on, now),
    ];

    expect(say(weather(() => ({})))).toEqual(['The weather suits it now, until 8 pm.', null]);

    const cold = say(weather((d, h) => (d < 17 && (h >= 14 || d > 15) ? { temp: 33 } : {})));
    expect(cold[0]).toMatch(/^First suitable day: Fri, .*Not now: below 40° from 2 pm\.$/);
    expect(cold[1]).toMatchObject({
      words: { phrase: expect.stringMatching(/^wait until Fri, /) },
    });

    const wind = say(weather((d, h) => (d < 18 && h !== 12 ? { windSpeed: 30 } : {})));
    expect(wind[0]).toMatch(/^First suitable day: Sat, .*Not now: too windy from 1 pm\.$/);

    const never = say(weather((_, h) => (h !== 12 ? { precipitation: 0.2 } : {})));
    expect(never[0]).toMatch(/^No suitable day in the forecast yet\. Not now: /);
    expect(never[1]).toEqual({ words: null });

    // Its own day has not come: fine weather today is not "good to spray" either.
    expect(
      say(
        weather(() => ({})),
        '2026-07-17'
      )[1]
    ).toMatchObject({
      words: { phrase: expect.stringMatching(/^wait until Fri, /) },
    });
  });
});

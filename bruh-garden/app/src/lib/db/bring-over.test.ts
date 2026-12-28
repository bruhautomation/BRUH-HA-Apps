// @vitest-environment node
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { TABLES } from '../../../../gateway/bring-over.mjs';
import { bringOver } from './bring-over';
import { execute, openForTest } from './sqlite';
import { TABLE_ORDER } from './schema';

let dir: string;
let file: string;
beforeEach(() => {
  dir = fs.mkdtempSync(path.join(os.tmpdir(), 'garden-'));
  file = path.join(dir, 'copy.json');
});
afterEach(() => fs.rmSync(dir, { recursive: true, force: true }));

function emptyGarden() {
  const db = openForTest();
  db.exec('DELETE FROM "app_settings"');
  return db;
}

function copyOf(tables: Record<string, unknown[]>, version = '0.3.3') {
  const all = Object.fromEntries(TABLES.map((t: string) => [t, tables[t] ?? []]));
  fs.writeFileSync(file, JSON.stringify({ version, tables: all }));
}

const crop = { id: 7, name: 'Figs', crop_group_id: null, is_active: false, created_at: 'then' };
const pick = { id: 417, crop_id: 7, variety_id: null, weight: 2.35, unit: 'lb', notes: 'é "x"' };

describe('a garden copied from GardenRX', () => {
  it('is asked for every table but the forecast', () => {
    expect([...TABLES].sort()).toEqual(TABLE_ORDER.filter((t) => t !== 'weather_cache').sort());
  });

  it('refuses a copy whose rows did not all arrive, and keeps nothing of it', () => {
    copyOf({ crops: [crop], harvests: [pick, { ...pick, id: 418, weight: '1.50' }] });
    const db = emptyGarden();
    // SQLite keeps the text '1.50' as the number 1.5: a difference.
    expect(() => bringOver(db, file, {})).toThrow(/harvests did not come over whole/);
    expect(db.prepare('SELECT * FROM "crops"').all()).toEqual([]);
  });

  it('keeps ids and values, once', () => {
    const whole = { ...pick, harvested_at: '2026-10-01', created_at: '2026-10-02' };
    const kept = { ...crop, track_fungicide: true, track_insecticide: false };
    const priced = { price_market_per_lb: 4, price_grocery_per_lb: null, avg_lb_per_count: 0.1 };
    copyOf({ crops: [{ ...kept, ...priced }], harvests: [whole] });
    const db = emptyGarden();
    expect(bringOver(db, file, { seeded: '2' })).toBe(true);
    expect(execute(db, { table: 'harvests', action: 'select' }).data).toEqual([whole]);
    expect(db.prepare(`SELECT "value" FROM "garden_meta" WHERE "key" = 'seeded'`).all()).toEqual([
      { value: '2' },
    ]);
    db.exec('DELETE FROM "harvests"');
    expect(bringOver(db, file, {})).toBe(false);
    expect(execute(db, { table: 'harvests', action: 'select' }).data).toEqual([]);
  });
});

/**
 * Loads the garden copied out of GardenRX, this app's name before 0.4.0
 * (`gateway/bring-over.mjs` makes the copy).
 *
 * All of it or none: the rows go in with their ids in one transaction, are
 * read back and compared with the copy, and any difference undoes the lot and
 * is thrown, so the app never opens on part of a garden.
 */

import fs from 'node:fs';
import type { SqliteDb } from './sqlite';
import { decode, encode, q } from './codec';
import { SCHEMA, TABLE_ORDER } from './schema';

const DONE_KEY = 'brought_over';
/** The forecast, which is fetched again. */
const NOT_KEPT = 'weather_cache';

type Row = Record<string, unknown>;
interface Copy {
  version: string;
  tables: Record<string, Row[]>;
}

/** One string per row that is the same for the same values in any order. */
const canonical = (value: unknown): string =>
  JSON.stringify(value, (_key, v) =>
    v && typeof v === 'object' && !Array.isArray(v)
      ? Object.fromEntries(Object.entries(v).sort(([a], [b]) => (a < b ? -1 : 1)))
      : v
  );

const atLeast = (version: string, wanted: number[]): boolean => {
  const have = version.split('.').map(Number);
  for (const [i, n] of wanted.entries()) {
    if ((have[i] || 0) !== n) return (have[i] || 0) > n;
  }
  return true;
};

/**
 * True when a garden was loaded. `alreadyApplied` are the one-time catalog
 * changes GardenRX 0.3.1 and later had made: they are marked as done, so a row
 * somebody edited or deleted since stays as they left it.
 */
export function bringOver(
  db: SqliteDb,
  file: string | undefined,
  alreadyApplied: Record<string, string>
): boolean {
  if (!file || !fs.existsSync(/*turbopackIgnore: true*/ file)) return false;
  const done = db.prepare('SELECT 1 FROM "garden_meta" WHERE "key" = ?').all(DONE_KEY);
  if (done.length) return false;
  const copy = JSON.parse(fs.readFileSync(/*turbopackIgnore: true*/ file, 'utf8')) as Copy;
  const note = db.prepare('INSERT OR REPLACE INTO "garden_meta" ("key", "value") VALUES (?, ?)');
  db.exec('BEGIN');
  try {
    for (const name of TABLE_ORDER) {
      if (name === NOT_KEPT) continue;
      const table = SCHEMA[name];
      const rows = copy.tables[name];
      if (!Array.isArray(rows)) throw new Error(`the copied garden has no ${name}`);
      for (const row of rows) {
        const cols = Object.keys(row);
        const unknown = cols.find((c) => !Object.hasOwn(table.columns, c));
        if (unknown) throw new Error(`${name}.${unknown} has no place in this garden`);
        db.prepare(
          `INSERT INTO ${q(name)} (${cols.map(q).join(', ')}) VALUES (${cols.map(() => '?').join(', ')})`
        ).run(...cols.map((c) => encode(table.columns[c], row[c])));
      }
      // A column GardenRX did not have yet holds this garden's default.
      const columns = Object.keys(rows[0] ?? {});
      const kept = db
        .prepare(`SELECT * FROM ${q(name)}`)
        .all()
        .map((r) => {
          const all = decode(table, r);
          return canonical(Object.fromEntries(columns.map((c) => [c, all[c]])));
        })
        .sort();
      const wanted = rows.map(canonical).sort();
      if (kept.length !== wanted.length || kept.some((r, i) => r !== wanted[i])) {
        throw new Error(`${name} did not come over whole`);
      }
    }
    if (atLeast(copy.version, [0, 3, 1])) {
      for (const [key, value] of Object.entries(alreadyApplied)) note.run(key, value);
    }
    note.run(DONE_KEY, new Date().toISOString());
    db.exec('COMMIT');
    return true;
  } catch (e) {
    db.exec('ROLLBACK');
    throw e;
  }
}

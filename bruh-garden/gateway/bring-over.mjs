#!/usr/bin/env node
/**
 * Copies a garden out of GardenRX, this app's name and id before 0.4.0.
 *
 * To the Supervisor a new id is a new app with an empty /data, and no app can
 * open another's. But GardenRX lets the other apps in the house read what its
 * screens read, so its whole database is asked for the same way, table by
 * table, and written to one file that the new app loads before it first opens
 * (app/src/lib/db/bring-over.ts). GardenRX itself is only ever read.
 *
 * Usage: bring-over.mjs <http://host:port> <version> <file>
 */

import fs from 'node:fs';
import { setTimeout as sleep } from 'node:timers/promises';

/** Everything GardenRX kept, except its copy of the weather forecast. */
export const TABLES = [
  'crop_groups', 'active_ingredients', 'products', 'product_ingredients', 'crop_uses',
  'tank_mix_rules', 'phenology_calendar', 'crops', 'varieties', 'variety_stages',
  'spray_events', 'spray_event_products', 'spray_event_crops', 'garden_zones',
  'garden_cells', 'harvests', 'treatment_inventory', 'queued_sprays',
  'queued_spray_products', 'queued_spray_crops', 'garden_templates', 'garden_regions',
  'app_settings',
];

async function readTable(url, table) {
  const res = await fetch(`${url}/api/db`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ table, action: 'select', columns: '*' }),
    signal: AbortSignal.timeout(30_000),
  });
  const body = await res.json();
  if (!res.ok || body.error || !Array.isArray(body.data)) {
    throw new Error(`${table}: ${body.error?.message ?? `HTTP ${res.status}`}`);
  }
  return body.data;
}

async function readAll(url) {
  const tables = {};
  for (const table of TABLES) tables[table] = await readTable(url, table);
  return tables;
}

/** Read until two readings in a row agree, so no change is caught half made. */
export async function readGarden(url, { tries = 6, pause = 2000 } = {}) {
  let last = await readAll(url);
  for (let i = 1; i < tries; i++) {
    await sleep(pause);
    const next = await readAll(url);
    if (JSON.stringify(next) === JSON.stringify(last)) return next;
    last = next;
  }
  throw new Error('the garden kept changing while it was read');
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const [url, version, file] = process.argv.slice(2);
  try {
    const tables = await readGarden(url);
    fs.writeFileSync(`${file}.new`, JSON.stringify({ version, tables }), { flush: true });
    fs.renameSync(`${file}.new`, file);
    console.log(
      `Copied ${tables.harvests.length} harvests, ${tables.spray_events.length} sprays, ` +
        `${tables.crops.length} crops and ${tables.treatment_inventory.length} products in stock`
    );
  } catch (e) {
    console.error(`Could not copy the garden: ${e.message}`);
    process.exit(1);
  }
}

/** Rows between SQLite and the app: booleans, JSON and quoted names. */

import type { Column, Table } from './schema';

export type SqlValue = null | number | bigint | string | Uint8Array;

export const q = (ident: string) => `"${ident.replace(/"/g, '""')}"`;

export function encode(col: Column, value: unknown): SqlValue {
  if (value === null || value === undefined) return null;
  if (col.type === 'json') return JSON.stringify(value);
  if (col.type === 'bool') return value ? 1 : 0;
  if (typeof value === 'boolean') return value ? 1 : 0;
  if (typeof value === 'number' || typeof value === 'string' || typeof value === 'bigint') {
    return value;
  }
  throw new Error(`a ${typeof value} cannot be stored in a ${col.type} column`);
}

export function decode(table: Table, row: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(row)) {
    const col = table.columns[k];
    if (v === null || !col) out[k] = v;
    else if (col.type === 'bool') out[k] = Boolean(v);
    else if (col.type === 'json') {
      try {
        out[k] = JSON.parse(String(v));
      } catch {
        out[k] = v;
      }
    } else if (typeof v === 'bigint') out[k] = Number(v);
    else out[k] = v;
  }
  return out;
}

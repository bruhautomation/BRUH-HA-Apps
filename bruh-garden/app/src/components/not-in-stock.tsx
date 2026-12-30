'use client';

import { useRef, useState, type ReactNode } from 'react';
import type { Product } from '@/lib/database.types';
import { createClient } from '@/lib/db/client';
import { startStock } from '@/lib/log-spray';
import { similarInStock } from '@/lib/stock-match';
import { FormDialog } from '@/components/ui/form-dialog';
import { Button } from '@/components/ui/button';

type Ingredients = Parameters<typeof similarInStock>[3];
/** What the person said of one product: add it, leave it, or the id of the
 *  stocked product it really was. */
type Answer = 'add' | 'leave' | number;

/**
 * Asks about a spray's products that Your stock does not hold, before the spray
 * is logged. `ask` answers the lines to log, or null when the person cancelled
 * (then nothing is saved). A house that keeps no stock is never asked.
 */
export function useStockQuestion({
  products,
  stockedIds,
  ingredients,
}: {
  products: Product[];
  stockedIds: number[];
  ingredients: Ingredients;
}): {
  ask: <L extends { product_id: number }>(lines: L[]) => Promise<L[] | null>;
  dialog: ReactNode;
} {
  const [missing, setMissing] = useState<Array<{ product: Product; similar: Product[] }>>([]);
  const [answers, setAnswers] = useState<Record<number, Answer>>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const resolve = useRef<((a: Record<number, Answer> | null) => void) | null>(null);

  async function ask<L extends { product_id: number }>(lines: L[]): Promise<L[] | null> {
    const stocked = new Set(stockedIds);
    const used = new Set(lines.map((l) => l.product_id));
    const asked = products
      .filter((p) => stocked.size > 0 && used.has(p.id) && !stocked.has(p.id))
      .map((product) => ({
        product,
        similar: similarInStock(product, stocked, products, ingredients).filter(
          (p) => !used.has(p.id)
        ),
      }));
    if (!asked.length) return lines;
    setAnswers({});
    setError(null);
    setMissing(asked);
    const said = await new Promise<Record<number, Answer> | null>((r) => (resolve.current = r));
    setMissing([]);
    if (!said) return null;
    return lines.map((l) => {
      const a = said[l.product_id];
      return typeof a === 'number' ? { ...l, product_id: a } : l;
    });
  }

  function finish(said: Record<number, Answer> | null) {
    resolve.current?.(said);
    resolve.current = null;
  }

  async function submit() {
    setSaving(true);
    setError(null);
    for (const { product } of missing) {
      if (answers[product.id] !== 'add') continue;
      const failed = await startStock(createClient(), product);
      if (failed) {
        setSaving(false);
        setError(`${product.brand} was not added to your stock, and nothing was logged: ${failed}`);
        return;
      }
      // Added: a second try after a later one fails must not add it twice.
      setAnswers((a) => ({ ...a, [product.id]: 'leave' }));
    }
    setSaving(false);
    finish(answers);
  }

  // Two products never become the same one: each stocked one is offered once.
  const takenBy = (id: number, by: number) =>
    missing.some((m) => m.product.id !== by && answers[m.product.id] === id);

  const dialog = (
    <FormDialog
      open={missing.length > 0}
      onOpenChange={(open) => !open && !saving && finish(null)}
      title="Not in your stock"
      className="sm:max-w-md"
      footer={
        <>
          <Button variant="outline" className="h-11" onClick={() => finish(null)} disabled={saving}>
            Cancel
          </Button>
          <Button
            className="h-11"
            onClick={submit}
            disabled={saving || missing.some((m) => answers[m.product.id] === undefined)}
          >
            {saving ? 'Saving…' : 'Log spray'}
          </Button>
        </>
      }
    >
      <div className="max-h-[60vh] space-y-4 overflow-y-auto">
        {missing.map(({ product, similar }) => {
          const choices: Array<[Answer, string]> = [
            ...similar
              .filter((p) => !takenBy(p.id, product.id))
              .map((p): [Answer, string] => [p.id, `I used ${p.brand}, which is in stock`]),
            ['add', 'Add it to your stock, as one full container'],
            ['leave', 'Log it and leave the stock as it is'],
          ];
          return (
            <fieldset key={product.id}>
              <legend className="text-base font-medium">
                {product.brand} is not in your stock.
              </legend>
              {choices.map(([answer, label]) => (
                <label key={answer} className="flex min-h-11 items-center gap-3 text-base">
                  <input
                    type="radio"
                    name={`stock-${product.id}`}
                    checked={answers[product.id] === answer}
                    onChange={() => setAnswers((a) => ({ ...a, [product.id]: answer }))}
                    className="size-5 shrink-0 accent-emerald-600"
                  />
                  <span className="min-w-0 break-words">{label}</span>
                </label>
              ))}
            </fieldset>
          );
        })}
        {error && (
          <p role="alert" className="text-base text-danger">
            {error}
          </p>
        )}
      </div>
    </FormDialog>
  );

  return { ask, dialog };
}

'use client';

import { useState } from 'react';
import type { Product } from '@/lib/database.types';
import { AlertTriangle, Check, Search, X } from 'lucide-react';
import type { InterlockResult } from '@/lib/interlocks';
import { productLabel } from '@/lib/product-label';
import { ACTIVE_PRODUCT_IDS } from '@/config/active-products';

/** Why the planner's rules stop a mix, one line each. */
export function BlockLines({ blocks }: { blocks: InterlockResult[] }) {
  if (blocks.length === 0) return null;
  return (
    <div className="space-y-1" role="alert">
      {blocks.map((b, i) => (
        <div key={i} className="flex items-start gap-2 text-xs">
          <AlertTriangle className="w-3.5 h-3.5 text-terra-500 shrink-0 mt-0.5" />
          <p>
            <span className="font-semibold text-terra-700">{b.rule}.</span>
            <span className="text-terra-600"> {b.explanation}</span>
          </p>
        </div>
      ))}
    </div>
  );
}

export function QueuedEditPanel({
  allProducts,
  selectedProducts,
  rates,
  units,
  labelFor,
  blocks,
  notes,
  ingredientMap,
  onToggleProduct,
  onRateChange,
  onNotesChange,
  onSave,
  onCancel,
  saving,
}: {
  allProducts: Product[];
  selectedProducts: number[];
  rates: Record<number, number>;
  units: Record<number, string>;
  /** The label maximum on this spray's crops, and the crops it is not labelled for. */
  labelFor: (pid: number) => {
    max: { rate: number | null; unit: string } | null;
    offLabel: string[];
  };
  blocks: InterlockResult[];
  notes: string;
  ingredientMap: Map<number, Array<{ name: string }>>;
  onToggleProduct: (pid: number) => void;
  onRateChange: (pid: number, rate: number) => void;
  onNotesChange: (notes: string) => void;
  onSave: () => void;
  onCancel: () => void;
  saving: boolean;
}) {
  const [search, setSearch] = useState('');

  // When searching, only show active products (with selected ones still
  // visible). With no search, show whatever was already selected on this queued
  // spray, even if a product has since been deactivated.
  const filtered = search
    ? allProducts.filter(
        (p) =>
          (ACTIVE_PRODUCT_IDS.has(p.id) || selectedProducts.includes(p.id)) &&
          p.brand.toLowerCase().includes(search.toLowerCase())
      )
    : allProducts.filter((p) => selectedProducts.includes(p.id));

  return (
    <div className="border-t border-emerald-200/30 px-4 py-4 space-y-3">
      <p className="text-xs font-medium tracking-widest uppercase text-muted-foreground">
        Edit Products
      </p>

      <div className="relative">
        <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-muted-foreground" />
        <input
          type="text"
          placeholder="Search products to add..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="w-full pl-8 pr-3 py-2 text-xs rounded-lg ring-1 ring-border/60 bg-card focus:outline-none focus:ring-2 focus:ring-emerald-400/50"
        />
        {search && (
          <button
            onClick={() => setSearch('')}
            className="absolute right-2 top-1/2 -translate-y-1/2"
          >
            <X className="w-3 h-3 text-muted-foreground" />
          </button>
        )}
      </div>

      <div className="max-h-48 overflow-y-auto space-y-1">
        {filtered.map((p) => {
          const selected = selectedProducts.includes(p.id);
          const label = selected ? labelFor(p.id) : null;
          return (
            <div key={p.id}>
              <button
                onClick={() => onToggleProduct(p.id)}
                className={`w-full flex items-center gap-2 rounded-lg px-3 py-2 text-left text-xs transition-colors ${
                  selected ? 'bg-leaf-tint ring-1 ring-leaf-lt' : 'hover:bg-muted/50'
                }`}
              >
                <div
                  className={`w-3.5 h-3.5 rounded-md border-2 flex items-center justify-center shrink-0 ${
                    selected ? 'bg-emerald-600 border-emerald-600' : 'border-muted-foreground/30'
                  }`}
                >
                  {selected && <Check className="w-2 h-2 text-white" />}
                </div>
                <span className={selected ? 'font-medium' : 'text-muted-foreground'}>
                  {productLabel(p.brand, ingredientMap.get(p.id))}
                </span>
              </button>
              {selected && (
                <div className="flex flex-wrap items-center gap-2 pl-8 pr-2 py-1">
                  <label
                    htmlFor={`queued-rate-${p.id}`}
                    className="text-xs text-muted-foreground shrink-0"
                  >
                    Rate:
                  </label>
                  <input
                    id={`queued-rate-${p.id}`}
                    type="number"
                    step="0.1"
                    value={rates[p.id] ?? ''}
                    onChange={(e) => onRateChange(p.id, parseFloat(e.target.value) || 0)}
                    className="w-20 h-6 text-xs rounded-md border ring-1 ring-border/40 px-2 bg-card focus:outline-none focus:ring-emerald-400/50"
                    placeholder="e.g. 1.5"
                  />
                  <span className="text-xs text-muted-foreground">
                    {units[p.id] ?? 'fl oz/gal'}
                    {label?.max?.rate != null &&
                      ` (label maximum ${label.max.rate} ${label.max.unit})`}
                  </span>
                  {!!label?.offLabel.length && (
                    <span className="basis-full text-xs font-medium text-terra-700">
                      Not labelled for {label.offLabel.join(', ')}.
                    </span>
                  )}
                </div>
              )}
            </div>
          );
        })}
        {search && filtered.length === 0 && (
          <p className="text-xs text-muted-foreground text-center py-3">
            No products match &quot;{search}&quot;
          </p>
        )}
      </div>

      <input
        type="text"
        placeholder="Notes (optional)"
        value={notes}
        onChange={(e) => onNotesChange(e.target.value)}
        className="w-full px-3 py-2 text-xs rounded-lg ring-1 ring-border/60 bg-card focus:outline-none focus:ring-2 focus:ring-emerald-400/50"
      />

      <BlockLines blocks={blocks} />

      <div className="flex gap-2">
        <button
          onClick={onCancel}
          className="flex-1 rounded-lg py-2 text-xs font-medium text-muted-foreground ring-1 ring-border hover:bg-muted transition-colors"
        >
          Cancel
        </button>
        <button
          onClick={onSave}
          disabled={saving || selectedProducts.length === 0 || blocks.length > 0}
          className="flex-[2] bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-50 rounded-lg py-2 text-xs font-medium transition-colors"
        >
          {saving ? 'Saving...' : 'Save Changes'}
        </button>
      </div>
    </div>
  );
}

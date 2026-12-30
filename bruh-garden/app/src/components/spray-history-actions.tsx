'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import type {
  CropUse,
  Product,
  Crop,
  CropGroup,
  SprayEvent,
  SprayEventProduct,
  SprayEventCrop,
} from '@/lib/database.types';
import { createClient } from '@/lib/db/client';
import { DialogFooter } from '@/components/ui/dialog';
import { FormDialog, ConfirmDialog } from '@/components/ui/form-dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { Plus, Pencil, Trash2, X, Search } from 'lucide-react';
import { productLabel } from '@/lib/product-label';
import { ACTIVE_PRODUCT_IDS } from '@/config/active-products';
import { useStockQuestion } from '@/components/not-in-stock';
import { CropChips } from '@/components/crop-chips';
import { useToast } from '@/components/ui/toast';
import { RATE_UNITS } from '@/lib/dose';
import { gardenStamp } from '@/lib/garden-clock';
import { clearQueuedBy, deductStock, recordSpray, replaceRows } from '@/lib/log-spray';
import { labelRate } from '@/lib/mix-planner';
import { useSprayerGallons } from '@/lib/use-sprayer-gallons';

type IngredientMap = Map<number, Array<{ name: string }>>;

// Searchable product picker — shows selected products + search to add more
function SearchableProductPicker({
  products,
  selectedIds,
  rates,
  units,
  ingredientMap,
  onToggle,
  onRateChange,
  onUnitChange,
}: {
  products: Product[];
  selectedIds: number[];
  rates: Record<number, string>;
  units: Record<number, string>;
  ingredientMap: IngredientMap;
  onToggle: (pid: number) => void;
  onRateChange: (pid: number, val: string) => void;
  onUnitChange: (pid: number, val: string) => void;
}) {
  const [search, setSearch] = useState('');
  const unitOf = (pid: number) => units[pid] ?? 'fl oz/gal';

  // Show selected products first (even if no longer in the active list, so we
  // can render the existing selection on an old spray event); only allow active
  // products to be picked through search.
  const selected = products.filter((p) => selectedIds.includes(p.id));
  const searchResults = search
    ? products
        .filter((p) => ACTIVE_PRODUCT_IDS.has(p.id))
        .filter(
          (p) => !selectedIds.includes(p.id) && p.brand.toLowerCase().includes(search.toLowerCase())
        )
        .slice(0, 10)
    : [];

  return (
    <div className="space-y-2">
      <Label className="text-xs font-medium text-muted-foreground">Products</Label>

      {/* Selected products */}
      {selected.length > 0 && (
        <div className="space-y-1">
          {selected.map((p) => (
            <div key={p.id} className="rounded-lg bg-leaf-tint ring-1 ring-leaf-lt px-3 py-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium">
                  {productLabel(p.brand, ingredientMap.get(p.id))}
                </span>
                <button
                  type="button"
                  onClick={() => onToggle(p.id)}
                  className="text-muted-foreground hover:text-terra-500 p-0.5"
                >
                  <X className="w-3 h-3" />
                </button>
              </div>
              <div className="flex items-center gap-2 mt-1">
                <label className="text-xs text-muted-foreground shrink-0">Rate:</label>
                <Input
                  type="number"
                  step="0.1"
                  placeholder="e.g., 1.5"
                  value={rates[p.id] ?? ''}
                  onChange={(e) => onRateChange(p.id, e.target.value)}
                  className="h-6 text-xs rounded-md w-20"
                />
                <select
                  aria-label="Rate unit"
                  value={unitOf(p.id)}
                  onChange={(e) => onUnitChange(p.id, e.target.value)}
                  className="h-6 text-xs rounded-md ring-1 ring-border/60 bg-card px-1 focus:outline-none"
                >
                  {/* The row's own unit is always there to go back to: the
                      catalog has a few ("oz/100 gal") the list spells otherwise. */}
                  {[...new Set<string>([unitOf(p.id), ...RATE_UNITS])].map((u) => (
                    <option key={u} value={u}>
                      {u}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Search to add */}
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
            type="button"
            onClick={() => setSearch('')}
            className="absolute right-2.5 top-1/2 -translate-y-1/2"
          >
            <X className="w-3 h-3 text-muted-foreground" />
          </button>
        )}
      </div>

      {/* Search results */}
      {searchResults.length > 0 && (
        <div className="max-h-32 overflow-y-auto space-y-0.5 rounded-lg ring-1 ring-border/40 p-1">
          {searchResults.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => {
                onToggle(p.id);
                setSearch('');
              }}
              className="w-full flex items-center gap-2 rounded-md px-3 py-2 text-xs text-left hover:bg-emerald-50 transition-colors"
            >
              <Plus className="w-3 h-3 text-emerald-500 shrink-0" />
              <span>{productLabel(p.brand, ingredientMap.get(p.id))}</span>
            </button>
          ))}
        </div>
      )}
      {search && searchResults.length === 0 && (
        <p className="text-xs text-muted-foreground text-center py-2">
          No products match &ldquo;{search}&rdquo;
        </p>
      )}
    </div>
  );
}

interface Props {
  products: Product[];
  crops: Crop[];
  cropGroups: CropGroup[];
  cropUses: CropUse[];
  ingredientMap: IngredientMap;
}

interface SprayFormState {
  date: string;
  notes: string;
  volumeGallons: string;
  selectedProductIds: number[];
  selectedCropIds: number[];
  rates: Record<number, string>;
  units: Record<number, string>;
}

function emptyForm(gallons: number): SprayFormState {
  return {
    // The garden's own day: the browser's or UTC's can be the one before or after.
    date: gardenStamp(new Date()).slice(0, 10),
    notes: '',
    volumeGallons: String(gallons),
    selectedProductIds: [],
    selectedCropIds: [],
    rates: {},
    units: {},
  };
}

/**
 * The form with each product at its label maximum for the crops picked (for
 * every crop of the garden until one is), until its rate or unit is typed.
 */
function withLabelRates(typed: SprayFormState, cropUses: CropUse[], crops: Crop[]): SprayFormState {
  const groupIds = (
    typed.selectedCropIds.length ? crops.filter((c) => typed.selectedCropIds.includes(c.id)) : crops
  ).map((c) => c.crop_group_id);
  const form = { ...typed, rates: { ...typed.rates }, units: { ...typed.units } };
  for (const pid of typed.selectedProductIds) {
    const label = labelRate(cropUses, pid, groupIds, true);
    if (!label || typed.units[pid] !== undefined) continue;
    form.units[pid] = label.unit;
    if (label.rate != null) form.rates[pid] = String(label.rate);
  }
  return form;
}

/** A rate or a unit was typed: the pair stays as shown from then on. */
const typeRate = (
  typed: SprayFormState,
  shown: SprayFormState,
  pid: number,
  val: { rate?: string; unit?: string }
) => ({
  rates: { ...typed.rates, [pid]: val.rate ?? shown.rates[pid] ?? '' },
  units: { ...typed.units, [pid]: val.unit ?? shown.units[pid] ?? 'fl oz/gal' },
});

/** The lines of a spray as the form has them. */
const linesOf = (form: SprayFormState) =>
  form.selectedProductIds.map((pid) => ({
    product_id: pid,
    rate_applied: form.rates[pid] ? parseFloat(form.rates[pid]) : null,
    rate_unit: form.units[pid] ?? 'fl oz/gal',
  }));

export function AddSprayButton({
  products,
  crops,
  cropGroups,
  cropUses,
  ingredientMap,
  stockedIds,
}: Props & { stockedIds: number[] }) {
  const router = useRouter();
  const { toast } = useToast();
  const [sprayerGallons] = useSprayerGallons();
  const [open, setOpen] = useState(false);
  const [typed, setForm] = useState<SprayFormState>(() => emptyForm(sprayerGallons));
  const [fromStock, setFromStock] = useState(true);
  const [saving, setSaving] = useState(false);
  const { ask, dialog } = useStockQuestion({ products, stockedIds, ingredients: ingredientMap });

  const form = withLabelRates(typed, cropUses, crops);

  function show() {
    setForm(emptyForm(sprayerGallons));
    setFromStock(true);
    setOpen(true);
  }

  async function save() {
    if (form.selectedProductIds.length === 0 || form.selectedCropIds.length === 0) return;
    const lines = await ask(linesOf(form));
    if (!lines) return;
    setSaving(true);
    const db = createClient();
    const gallons = parseFloat(form.volumeGallons) || null;

    const event = await recordSpray(db, {
      date: form.date,
      notes: form.notes || null,
      gallons,
      lines,
      cropIds: form.selectedCropIds,
    });
    if ('error' in event) {
      console.error('Logging a spray failed:', event.error);
      setSaving(false);
      toast({
        variant: 'error',
        title: "Couldn't log spray",
        description: 'Nothing was saved — check your connection and try again.',
      });
      return;
    }
    await clearQueuedBy(db, form.date, form.selectedCropIds, form.selectedProductIds);
    if (fromStock)
      await deductStock(db, lines, gallons ?? sprayerGallons, new Date(), event.created_at);

    setSaving(false);
    setOpen(false);
    toast({ variant: 'success', title: 'Spray logged' });
    router.refresh();
  }

  return (
    <>
      <button
        onClick={show}
        className="inline-flex items-center gap-2 rounded-full bg-emerald-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-emerald-700"
      >
        <Plus className="w-3.5 h-3.5" />
        Log Spray
      </button>

      <FormDialog
        open={open}
        onOpenChange={setOpen}
        title="Log Spray Event"
        className="sm:max-w-md"
      >
        <div className="space-y-4 mt-1 max-h-[60vh] overflow-y-auto">
          {/* Date + total mix volume */}
          <div className="flex gap-2">
            <div className="flex-1 space-y-2">
              <Label className="text-xs font-medium text-muted-foreground">Date</Label>
              <Input
                type="date"
                value={form.date}
                onChange={(e) => setForm({ ...typed, date: e.target.value })}
                className="rounded-lg"
              />
            </div>
            <div className="w-28 space-y-2">
              <Label className="text-xs font-medium text-muted-foreground">Volume (gal)</Label>
              <Input
                type="number"
                step="0.25"
                min="0.25"
                value={form.volumeGallons}
                onChange={(e) => setForm({ ...typed, volumeGallons: e.target.value })}
                placeholder="4"
                className="rounded-lg tabular-nums"
              />
            </div>
          </div>

          {/* Products — searchable */}
          <SearchableProductPicker
            products={products}
            selectedIds={form.selectedProductIds}
            rates={form.rates}
            units={form.units}
            ingredientMap={ingredientMap}
            onToggle={(pid) =>
              setForm({
                ...typed,
                selectedProductIds: form.selectedProductIds.includes(pid)
                  ? form.selectedProductIds.filter((id) => id !== pid)
                  : [...form.selectedProductIds, pid],
              })
            }
            onRateChange={(pid, val) =>
              setForm({ ...typed, ...typeRate(typed, form, pid, { rate: val }) })
            }
            onUnitChange={(pid, val) =>
              setForm({ ...typed, ...typeRate(typed, form, pid, { unit: val }) })
            }
          />

          {/* Crops */}
          <div className="space-y-2">
            <Label className="text-xs font-medium text-muted-foreground">Crops Sprayed</Label>
            <CropChips
              crops={crops}
              cropGroups={cropGroups}
              selectedIds={form.selectedCropIds}
              onToggle={(id) =>
                setForm({
                  ...typed,
                  selectedCropIds: form.selectedCropIds.includes(id)
                    ? form.selectedCropIds.filter((x) => x !== id)
                    : [...form.selectedCropIds, id],
                })
              }
            />
          </div>

          {/* Notes */}
          <div className="space-y-2">
            <Label className="text-xs font-medium text-muted-foreground">Notes</Label>
            <Textarea
              placeholder="Optional notes..."
              value={form.notes}
              onChange={(e) => setForm({ ...typed, notes: e.target.value })}
              className="text-sm rounded-lg"
            />
          </div>

          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={fromStock}
              onChange={(e) => setFromStock(e.target.checked)}
              className="size-4 accent-emerald-600"
            />
            Take what it used out of stock
          </label>
        </div>

        <DialogFooter>
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="rounded-lg px-4 py-2 text-sm font-medium text-muted-foreground hover:bg-muted transition-colors"
          >
            Cancel
          </button>
          <button
            onClick={save}
            disabled={
              saving ||
              !form.date ||
              form.selectedProductIds.length === 0 ||
              form.selectedCropIds.length === 0
            }
            className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-emerald-700 disabled:opacity-50"
          >
            {saving ? 'Saving...' : 'Log Spray'}
          </button>
        </DialogFooter>
      </FormDialog>
      {dialog}
    </>
  );
}

export function SprayEventActions({
  event,
  eventProducts,
  eventCrops,
  allProducts,
  allCrops,
  cropGroups,
  cropUses,
  ingredientMap,
}: {
  event: SprayEvent;
  eventProducts: SprayEventProduct[];
  eventCrops: SprayEventCrop[];
  allProducts: Product[];
  allCrops: Crop[];
  cropGroups: CropGroup[];
  cropUses: CropUse[];
  ingredientMap: IngredientMap;
}) {
  const router = useRouter();
  const { toast } = useToast();
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [saving, setSaving] = useState(false);

  const asSaved = (): SprayFormState => ({
    date: event.date,
    notes: event.notes ?? '',
    volumeGallons: event.volume_gallons?.toString() ?? '',
    selectedProductIds: eventProducts.map((ep) => ep.product_id),
    selectedCropIds: eventCrops.map((ec) => ec.crop_id),
    rates: Object.fromEntries(
      eventProducts
        .filter((ep) => ep.rate_applied != null)
        .map((ep) => [ep.product_id, String(ep.rate_applied)])
    ),
    units: Object.fromEntries(
      eventProducts.map((ep) => [ep.product_id, ep.rate_unit || 'fl oz/gal'])
    ),
  });
  const [typed, setForm] = useState<SprayFormState>(asSaved);
  const form = withLabelRates(typed, cropUses, allCrops);

  async function saveEdit() {
    setSaving(true);
    const db = createClient();
    const parent = { spray_event_id: event.id };
    const cropRows = form.selectedCropIds.map((crop_id) => ({ crop_id }));
    const saved =
      (await replaceRows(db, 'spray_event_products', parent, linesOf(form))) &&
      (await replaceRows(db, 'spray_event_crops', parent, cropRows)) &&
      !(
        await db
          .from('spray_events')
          .update({
            date: form.date,
            notes: form.notes || null,
            volume_gallons: parseFloat(form.volumeGallons) || null,
          })
          .eq('id', event.id)
      ).error;

    setSaving(false);
    if (!saved) {
      toast({
        variant: 'error',
        title: "Couldn't save changes",
        description: 'Check your connection and save again.',
      });
      return;
    }
    setEditing(false);
    router.refresh();
  }

  async function deleteEvent() {
    setSaving(true);
    const supabase = createClient();
    const { error } = await supabase.from('spray_events').delete().eq('id', event.id);
    setSaving(false);
    if (error) {
      toast({
        variant: 'error',
        title: "Couldn't delete the spray",
        description: 'Check your connection and try again.',
      });
      return;
    }
    setDeleting(false);
    router.refresh();
  }

  return (
    <>
      {/* Action buttons */}
      <div className="flex gap-1 mt-2 pt-2 border-t border-black/[0.04]">
        <button
          onClick={() => {
            setForm(asSaved());
            setEditing(true);
          }}
          className="flex items-center gap-1 text-xs text-muted-foreground hover:text-emerald-700 transition-colors px-2 py-0.5 rounded-md"
        >
          <Pencil className="w-3 h-3" />
          Edit
        </button>
        <button
          onClick={() => setDeleting(true)}
          className="flex items-center gap-1 text-xs text-muted-foreground hover:text-terra-700 transition-colors px-2 py-0.5 rounded-md"
        >
          <Trash2 className="w-3 h-3" />
          Delete
        </button>
      </div>

      {/* Edit dialog */}
      <FormDialog
        open={editing}
        onOpenChange={setEditing}
        title="Edit Spray Event"
        className="sm:max-w-md"
      >
        <div className="space-y-4 mt-1 max-h-[60vh] overflow-y-auto">
          <div className="flex gap-2">
            <div className="flex-1 space-y-2">
              <Label className="text-xs font-medium text-muted-foreground">Date</Label>
              <Input
                type="date"
                value={form.date}
                onChange={(e) => setForm({ ...typed, date: e.target.value })}
                className="rounded-lg"
              />
            </div>
            <div className="w-28 space-y-2">
              <Label className="text-xs font-medium text-muted-foreground">Volume (gal)</Label>
              <Input
                type="number"
                step="0.25"
                min="0.25"
                value={form.volumeGallons}
                onChange={(e) => setForm({ ...typed, volumeGallons: e.target.value })}
                placeholder="4"
                className="rounded-lg tabular-nums"
              />
            </div>
          </div>

          <SearchableProductPicker
            products={allProducts}
            selectedIds={form.selectedProductIds}
            rates={form.rates}
            units={form.units}
            ingredientMap={ingredientMap}
            onToggle={(pid) =>
              setForm({
                ...typed,
                selectedProductIds: form.selectedProductIds.includes(pid)
                  ? form.selectedProductIds.filter((id) => id !== pid)
                  : [...form.selectedProductIds, pid],
              })
            }
            onRateChange={(pid, val) =>
              setForm({ ...typed, ...typeRate(typed, form, pid, { rate: val }) })
            }
            onUnitChange={(pid, val) =>
              setForm({ ...typed, ...typeRate(typed, form, pid, { unit: val }) })
            }
          />

          <div className="space-y-2">
            <Label className="text-xs font-medium text-muted-foreground">Crops</Label>
            <CropChips
              crops={allCrops}
              cropGroups={cropGroups}
              selectedIds={form.selectedCropIds}
              onToggle={(id) =>
                setForm({
                  ...typed,
                  selectedCropIds: form.selectedCropIds.includes(id)
                    ? form.selectedCropIds.filter((x) => x !== id)
                    : [...form.selectedCropIds, id],
                })
              }
            />
          </div>

          <div className="space-y-2">
            <Label className="text-xs font-medium text-muted-foreground">Notes</Label>
            <Textarea
              value={form.notes}
              onChange={(e) => setForm({ ...typed, notes: e.target.value })}
              className="text-sm rounded-lg"
            />
          </div>
        </div>

        <DialogFooter>
          <button
            onClick={() => setEditing(false)}
            className="rounded-lg px-4 py-2 text-sm font-medium text-muted-foreground hover:bg-muted transition-colors"
          >
            Cancel
          </button>
          <button
            onClick={saveEdit}
            disabled={
              saving ||
              !form.date ||
              form.selectedProductIds.length === 0 ||
              form.selectedCropIds.length === 0
            }
            className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-emerald-700 disabled:opacity-50"
          >
            {saving ? 'Saving...' : 'Save Changes'}
          </button>
        </DialogFooter>
      </FormDialog>

      {/* Delete confirmation */}
      <ConfirmDialog
        open={deleting}
        onOpenChange={setDeleting}
        title="Delete Spray Event?"
        description="This will permanently remove this spray event and all associated product and crop records. This cannot be undone."
        onConfirm={deleteEvent}
        loading={saving}
      />
    </>
  );
}

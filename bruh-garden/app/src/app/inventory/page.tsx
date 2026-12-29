import {
  fetchProducts,
  fetchInventory,
  fetchProductIngredients,
  fetchActiveIngredients,
  fetchCropUses,
  fetchCropGroups,
  fetchSprayHistory,
  buildIngredientRecord,
} from '@/lib/queries';
import { levelNotUpdated, usedNotStocked } from '@/lib/log-spray';
import { gardenStamp } from '@/lib/garden-clock';
import { areasByProduct } from '@/lib/product-area';
import { InventoryList } from '@/components/inventory-list';
import { SectionTabs, TREATMENT_TABS } from '@/components/shell/section-tabs';
import { PageShell } from '@/components/ui/page-shell';

export const dynamic = 'force-dynamic';

export default async function InventoryPage() {
  const [
    products,
    inventory,
    productIngredients,
    activeIngredients,
    cropUses,
    cropGroups,
    { sprayEvents, sprayEventProducts },
  ] = await Promise.all([
    fetchProducts(),
    fetchInventory(),
    fetchProductIngredients(),
    fetchActiveIngredients(),
    fetchCropUses(),
    fetchCropGroups(),
    fetchSprayHistory(),
  ]);
  // Rows a logged spray used without the level being set since.
  const usedSince = Object.fromEntries(levelNotUpdated(inventory, sprayEvents, sprayEventProducts));

  const ingredients = buildIngredientRecord(productIngredients, activeIngredients);
  const areas = areasByProduct(cropUses, cropGroups);

  return (
    <PageShell width="narrow" title="Products" meta="Your stock · on hand">
      <SectionTabs tabs={TREATMENT_TABS} />
      <InventoryList
        products={products}
        inventory={inventory}
        ingredients={ingredients}
        areas={areas}
        usedSince={usedSince}
        notStocked={usedNotStocked(
          inventory,
          sprayEvents,
          sprayEventProducts,
          gardenStamp(new Date()).slice(0, 10)
        )}
      />
    </PageShell>
  );
}

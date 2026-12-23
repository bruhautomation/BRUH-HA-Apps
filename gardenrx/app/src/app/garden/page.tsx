import { createClient } from '@/lib/db/server';
import { fetchVarieties, fetchCrops, fetchCropGroups } from '@/lib/queries';
import { GardenMap } from '@/components/garden-map';
import { PageShell } from '@/components/ui/page-shell';
import type { RegionType } from '@/lib/database.types';

export const dynamic = 'force-dynamic';

/** Types the template editor used to offer that the map never knew. */
const OLD_TYPES: Record<string, RegionType> = {
  bed: 'planting',
  custom: 'planting',
  bush: 'tree',
  cage: 'trellis',
};
const knownType = (type: RegionType): RegionType => OLD_TYPES[type] ?? type;

export default async function GardenPage() {
  const supabase = await createClient();

  const [varieties, crops, cropGroups, { data: zones }, { data: regions }, { data: templates }] =
    await Promise.all([
      fetchVarieties(),
      fetchCrops(),
      fetchCropGroups(),
      supabase.from('garden_zones').select('*').order('created_at'),
      supabase.from('garden_regions').select('*'),
      supabase.from('garden_templates').select('*').order('name'),
    ]);

  return (
    <PageShell width="wide" title="Garden" meta="Plan your space">
      <GardenMap
        zones={zones ?? []}
        regions={(regions ?? []).map((r) => ({ ...r, region_type: knownType(r.region_type) }))}
        templates={(templates ?? []).map((t) => ({
          ...t,
          element_type: knownType(t.element_type),
        }))}
        varieties={varieties}
        crops={crops}
        cropGroups={cropGroups}
      />
    </PageShell>
  );
}

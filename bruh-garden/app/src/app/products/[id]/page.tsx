import { createClient } from '@/lib/db/server';
import { Badge } from '@/components/ui/badge';
import { DoseCalculator } from '@/components/dose-calculator';
import { LabelViewer } from '@/components/label-viewer';
import { notFound } from 'next/navigation';
import Link from 'next/link';
import {
  ArrowLeft,
  Bug,
  Clock,
  CloudRain,
  Thermometer,
  CalendarClock,
  Shield,
  Droplets,
  FlaskConical,
  Leaf,
  ChevronDown,
  Eye,
  Hand,
  Shirt,
  Wind,
  ExternalLink,
} from 'lucide-react';
import { ProductAvatar } from '@/components/product-avatar';
import { avatarTypeFor } from '@/lib/product-visual';
import type {
  Product,
  ProductIngredient,
  ActiveIngredient,
  CropUse,
  CropGroup,
  Crop,
  SprayEvent,
  SprayEventCrop,
  SprayEventProduct,
} from '@/lib/database.types';
import { rateRange } from '@/lib/dose';
import { signalWordColors, typeColors } from '@/lib/theme';
import { PageShell } from '@/components/ui/page-shell';
import { SectionHeader } from '@/components/ui/section-header';
import { packSize } from '@/lib/stock-amount';
import { seasonApplications } from '@/lib/interlocks';
import { gardenStamp } from '@/lib/garden-clock';
import { activeCount, resistanceGroups } from '@/lib/resistance-groups';
import { LABEL_RESPRAY, resprayText } from '@/config/label-respray';

export const dynamic = 'force-dynamic';

const ppeIcons: Record<string, typeof Eye> = {
  eye_protection: Eye,
  gloves: Hand,
  long_sleeves: Shirt,
  respirator: Wind,
};

export default async function ProductDetailPage(props: PageProps<'/products/[id]'>) {
  const { id } = await props.params;
  const supabase = await createClient();

  const productId = parseInt(id);

  // These reads are independent — run them in one round-trip batch.
  const [
    { data: _product },
    { data: _productIngredients },
    { data: _activeIngredients },
    { data: _cropUses },
    { data: _cropGroups },
    { data: _sprayEventProducts },
    { data: _sprayEventCrops },
    { data: _sprayEvents },
    { data: _crops },
  ] = await Promise.all([
    supabase.from('products').select('*').eq('id', productId).single(),
    supabase.from('product_ingredients').select('*').eq('product_id', productId),
    supabase.from('active_ingredients').select('*'),
    supabase.from('crop_uses').select('*').eq('product_id', productId),
    supabase.from('crop_groups').select('*'),
    supabase.from('spray_event_products').select('*').eq('product_id', productId),
    supabase.from('spray_event_crops').select('*'),
    supabase.from('spray_events').select('*'),
    supabase.from('crops').select('*').order('name'),
  ]);

  const product = _product as Product | null;
  if (!product) notFound();

  const productIngredients = (_productIngredients ?? []) as ProductIngredient[];
  const activeIngredients = (_activeIngredients ?? []) as ActiveIngredient[];
  const cropUses = (_cropUses ?? []) as CropUse[];
  const cropGroups = (_cropGroups ?? []) as CropGroup[];
  const sprayEventProducts = (_sprayEventProducts ?? []) as SprayEventProduct[];

  const ingredients = productIngredients.map((pi) => ({
    ...pi,
    ingredient: activeIngredients.find((a) => a.id === pi.ingredient_id),
  }));

  const ppe = product.ppe_requirements as Record<string, unknown> | null;
  const ppeItems = ppe
    ? Object.entries(ppe)
        .filter(([, v]) => v)
        .map(([k, v]) => ({
          key: k,
          label: typeof v === 'string' ? `${k.replace(/_/g, ' ')}: ${v}` : k.replace(/_/g, ' '),
        }))
    : [];

  // This year's sprays of it, crop by crop: a label's seasonal maximum is per
  // crop, so the crop nearest its own maximum is the one to show.
  const today = gardenStamp(new Date()).slice(0, 10);
  const history = {
    sprayEvents: (_sprayEvents ?? []) as SprayEvent[],
    sprayEventProducts,
    sprayEventCrops: (_sprayEventCrops ?? []) as SprayEventCrop[],
  };
  const usedOn = ((_crops ?? []) as Crop[])
    .map((c) => ({
      crop: c,
      used: seasonApplications(productId, c.id, history, today),
      max: cropUses.find((cu) => cu.crop_group_id === c.crop_group_id)?.max_apps_per_season ?? null,
    }))
    .filter((u) => u.used > 0)
    .sort((a, b) => (b.max ? b.used / b.max : 0) - (a.max ? a.used / a.max : 0) || b.used - a.used);
  const mostUsed = usedOn[0];

  // Build spec items for the stat grid
  const specItems: { icon: typeof Clock; label: string; value: string; wrap?: boolean }[] = [];

  if (ingredients[0]?.ingredient?.mode_of_action) {
    specItems.push({
      icon: FlaskConical,
      label: 'Mode of Action',
      value: ingredients[0].ingredient.mode_of_action,
    });
  }
  if (product.bee_toxicity) {
    specItems.push({ icon: Bug, label: 'Bee Toxicity', value: product.bee_toxicity });
  }
  if (product.rei_hours != null) {
    specItems.push({ icon: Clock, label: 'REI', value: `${product.rei_hours} hrs` });
  }
  if (product.rain_fastness_hours != null) {
    specItems.push({
      icon: CloudRain,
      label: 'Rain-fast',
      value: `${product.rain_fastness_hours} hrs`,
    });
  }
  if (product.cover_spray_interval_days != null) {
    specItems.push({
      icon: CalendarClock,
      label: 'Cover Interval',
      value: `${product.cover_spray_interval_days} days`,
    });
  } else {
    const label = LABEL_RESPRAY[productId];
    const respray = resprayText(product);
    specItems.push({
      icon: CalendarClock,
      label: 'Re-spray',
      value: label
        ? `${label.text[0].toUpperCase()}${label.text.slice(1)}${respray.note ? `. ${respray.note}` : ''}`
        : label === null
          ? 'No number of days on the label'
          : 'Check the label',
      wrap: true,
    });
  }
  if (product.rain_tolerance_inches != null) {
    specItems.push({
      icon: Droplets,
      label: 'Rain Tolerance',
      value: `${product.rain_tolerance_inches}" cumul.`,
    });
  }
  if (product.temp_min != null || product.temp_max != null) {
    specItems.push({
      icon: Thermometer,
      label: 'Temp Range',
      value: `${product.temp_min ?? '\u2014'}\u00b0 \u2013 ${product.temp_max ?? '\u2014'}\u00b0F`,
    });
  }
  specItems.push({
    icon: CalendarClock,
    label: 'Used This Season',
    value: mostUsed
      ? `${mostUsed.crop.name} ${mostUsed.used}${mostUsed.max != null ? ` of ${mostUsed.max}` : ''}`
      : 'Not yet',
  });

  return (
    <PageShell width="narrow" stagger>
      {/* Back link */}
      <Link href="/products" className="btn btn-ghost">
        <ArrowLeft className="size-4" />
        Products
      </Link>

      {/* Hero header */}
      <div className="space-y-3">
        <div className="flex items-start gap-4">
          <ProductAvatar
            productId={productId}
            type={avatarTypeFor(ingredients.flatMap((pi) => pi.ingredient ?? []))}
            brand={product.brand}
            imageUrl={product.image_url}
            className="w-16 h-16"
            iconClassName="w-8 h-8"
          />
          <div className="flex-1 min-w-0">
            <div className="flex items-start justify-between gap-3">
              <h1 className="text-xl font-heading font-semibold tracking-tight text-foreground">
                {product.brand}
              </h1>
              {product.signal_word && (
                <Badge
                  className={`rounded-full text-xs font-medium px-3 py-1 shrink-0 ${signalWordColors[product.signal_word]}`}
                >
                  {product.signal_word}
                </Badge>
              )}
            </div>
            {/* Active ingredient, always under the product name */}
            {ingredients.length > 0 && (
              <p className="text-sm text-foreground/70 mt-0.5">
                {ingredients
                  .map((pi) => pi.ingredient?.name)
                  .filter(Boolean)
                  .join(' + ')}
              </p>
            )}
            <div className="flex items-center gap-2 text-sm text-muted-foreground mt-0.5">
              {product.manufacturer && <span>{product.manufacturer}</span>}
              {product.manufacturer && product.epa_reg_number && (
                <span className="text-muted-foreground/30">&middot;</span>
              )}
              {product.epa_reg_number && (
                <span className="font-mono text-xs">EPA #{product.epa_reg_number}</span>
              )}
            </div>
          </div>
        </div>

        {/* Price + buy link */}
        {product.price_dollars != null && (
          <div className="flex items-center gap-3 rounded-xl bg-leaf-tint ring-1 ring-leaf-lt px-4 py-3">
            <div className="flex items-baseline gap-2">
              <span className="text-xl font-heading font-semibold text-positive tabular-nums">
                ${Number(product.price_dollars).toFixed(2)}
              </span>
              {product.price_size && (
                <span className="text-xs text-muted-foreground">
                  / {packSize(product.price_size)}
                </span>
              )}
            </div>
            <span className="text-xs text-muted-foreground ml-auto">≈ Amazon</span>
            <a
              href={
                product.retail_url ??
                `https://www.amazon.com/s?k=${encodeURIComponent(product.brand)}`
              }
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 rounded-full bg-emerald-700 text-white px-3 py-2 text-xs font-medium hover:bg-emerald-800 transition-colors"
            >
              Buy
              <ExternalLink className="w-3 h-3" />
            </a>
          </div>
        )}
      </div>

      {/* Active Ingredients */}
      <details open className="group/section">
        <summary className="flex items-center justify-between mb-3 cursor-pointer list-none [&::-webkit-details-marker]:hidden select-none">
          <div className="flex items-center gap-2">
            <p className="text-xs font-medium tracking-widest uppercase text-muted-foreground">
              Active Ingredients
            </p>
            <span className="text-xs text-muted-foreground">
              ({activeCount(ingredients.flatMap((pi) => pi.ingredient ?? []))})
            </span>
          </div>
          <ChevronDown className="w-4 h-4 text-muted-foreground transition-transform group-open/section:rotate-180" />
        </summary>
        <div className="flex flex-wrap gap-2">
          {ingredients.map((pi) => {
            const type = pi.ingredient?.type;
            const colorClass = type
              ? (typeColors[type] ?? '')
              : 'bg-muted text-muted-foreground ring-1 ring-black/[0.04]';
            return (
              <div
                key={pi.ingredient_id}
                className={`inline-flex items-center gap-2 rounded-full px-4 py-2 text-sm font-medium ${colorClass}`}
              >
                <span>{pi.ingredient?.name}</span>
                {pi.concentration_pct && (
                  <span className="opacity-60 text-xs">{pi.concentration_pct}%</span>
                )}
                {pi.ingredient &&
                  resistanceGroups([pi.ingredient]).map((g) => (
                    <span
                      key={g.label}
                      className="bg-card/60 rounded-full px-2 py-0.5 text-xs font-semibold tracking-wide uppercase"
                    >
                      {g.label}
                    </span>
                  ))}
                {pi.ingredient?.is_single_site && (
                  <span className="bg-terra-100 text-terra-700 rounded-full px-2 py-0.5 text-xs font-semibold tracking-wide uppercase ring-1 ring-terra-200/60">
                    Single-site
                  </span>
                )}
              </div>
            );
          })}
        </div>
      </details>

      {/* Spec strip */}
      <details open className="group/section">
        <summary className="flex items-center justify-between mb-3 cursor-pointer list-none [&::-webkit-details-marker]:hidden select-none">
          <div className="flex items-center gap-2">
            <p className="text-xs font-medium tracking-widest uppercase text-muted-foreground">
              Specifications
            </p>
            <span className="text-xs text-muted-foreground">({specItems.length})</span>
          </div>
          <ChevronDown className="w-4 h-4 text-muted-foreground transition-transform group-open/section:rotate-180" />
        </summary>
        {specItems.length <= 1 ? (
          <div className="grid grid-cols-2 gap-2">
            {specItems.map((spec) => {
              const Icon = spec.icon;
              return (
                <div
                  key={spec.label}
                  className="rounded-xl bg-card p-3 shadow-sm ring-1 ring-black/[0.04] flex items-start gap-3"
                >
                  <div className="rounded-lg bg-emerald-50 p-2 shrink-0">
                    <Icon className="w-3.5 h-3.5 text-emerald-700" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-xs font-medium uppercase tracking-widest text-muted-foreground leading-none mb-1">
                      {spec.label}
                    </p>
                    <p
                      className={`text-sm font-medium text-foreground ${spec.wrap ? '' : 'truncate'}`}
                    >
                      {spec.value}
                    </p>
                  </div>
                </div>
              );
            })}
            <div className="col-span-2 rounded-xl bg-parchment-50/60 p-3 ring-1 ring-border/30">
              <p className="text-xs text-muted-foreground leading-relaxed">
                Detailed specifications not yet available for this product. See label for complete
                information.
              </p>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-2">
            {specItems.map((spec) => {
              const Icon = spec.icon;
              return (
                <div
                  key={spec.label}
                  className="rounded-xl bg-card p-3 shadow-sm ring-1 ring-black/[0.04] flex items-start gap-3"
                >
                  <div className="rounded-lg bg-emerald-50 p-2 shrink-0">
                    <Icon className="w-3.5 h-3.5 text-emerald-700" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-xs font-medium uppercase tracking-widest text-muted-foreground leading-none mb-1">
                      {spec.label}
                    </p>
                    <p
                      className={`text-sm font-medium text-foreground ${spec.wrap ? '' : 'truncate'}`}
                    >
                      {spec.value}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </details>

      {/* Safety & PPE -- warm terra-toned card */}
      <details open className="group/section">
        <summary className="flex items-center justify-between mb-3 cursor-pointer list-none [&::-webkit-details-marker]:hidden select-none">
          <div className="flex items-center gap-2">
            <p className="text-xs font-medium tracking-widest uppercase text-muted-foreground">
              Safety & Handling
            </p>
          </div>
          <ChevronDown className="w-4 h-4 text-muted-foreground transition-transform group-open/section:rotate-180" />
        </summary>
        <div className="rounded-xl bg-terra-50/60 p-4 ring-1 ring-terra-200/40 space-y-3">
          <div>
            <div className="flex items-center gap-2 mb-2">
              <Shield className="w-3.5 h-3.5 text-terra-600" />
              <p className="text-xs font-semibold text-terra-800">PPE Requirements</p>
            </div>
            {ppeItems.length > 0 ? (
              <div className="flex flex-wrap gap-2">
                {ppeItems.map(({ key, label }) => {
                  const Icon = ppeIcons[key] ?? Shield;
                  return (
                    <span
                      key={key}
                      className="capitalize inline-flex items-center gap-2 bg-paper-2 text-ink-2 px-3 py-1 rounded-full text-xs font-medium ring-1 ring-line"
                    >
                      <Icon className="w-3 h-3 text-terra-600" />
                      {label}
                    </span>
                  );
                })}
              </div>
            ) : (
              <p className="text-sm text-terra-700/80 leading-relaxed">
                Not on file. Wear what the label on the container says.
              </p>
            )}
          </div>
          {product.safety_notes && (
            <div>
              <p className="text-xs font-semibold text-terra-800 mb-0.5">Safety Notes</p>
              <p className="text-sm text-terra-700/80 leading-relaxed">{product.safety_notes}</p>
            </div>
          )}
          {product.first_aid_summary && (
            <div>
              <p className="text-xs font-semibold text-terra-800 mb-0.5">First Aid</p>
              <p className="text-sm text-terra-700/80 leading-relaxed">
                {product.first_aid_summary}
              </p>
            </div>
          )}
        </div>
      </details>

      {/* Crop Uses */}
      {cropUses.length > 0 && (
        <details open className="group/section">
          <summary className="flex items-center justify-between mb-3 cursor-pointer list-none [&::-webkit-details-marker]:hidden select-none">
            <div className="flex items-center gap-2">
              <p className="text-xs font-medium tracking-widest uppercase text-muted-foreground">
                Labeled Crops
              </p>
              <span className="text-xs text-muted-foreground">({cropUses.length})</span>
            </div>
            <ChevronDown className="w-4 h-4 text-muted-foreground transition-transform group-open/section:rotate-180" />
          </summary>
          <div className="space-y-3">
            {cropUses.map((cu) => {
              const group = cropGroups.find((g) => g.id === cu.crop_group_id);
              return (
                <details
                  key={cu.id}
                  className="group/card rounded-xl bg-card shadow-sm ring-1 ring-black/[0.04] overflow-hidden"
                >
                  <summary className="flex items-center justify-between gap-3 p-4 cursor-pointer select-none list-none [&::-webkit-details-marker]:hidden">
                    <div className="flex items-center gap-3">
                      <div className="rounded-lg bg-emerald-50 p-2">
                        <Leaf className="w-4 h-4 text-emerald-700" />
                      </div>
                      <div>
                        <p className="font-heading font-semibold text-sm">
                          {group?.name ?? 'Unknown'}
                        </p>
                        <p className="text-xs text-muted-foreground">
                          {rateRange(cu.rate_min, cu.rate_max)} {cu.rate_unit}
                          {cu.phi_days != null && <> &middot; {cu.phi_days}d PHI</>}
                        </p>
                      </div>
                    </div>
                    <ChevronDown className="w-4 h-4 text-muted-foreground transition-transform group-open/card:rotate-180" />
                  </summary>
                  <div className="px-4 pb-4 pt-0 space-y-3">
                    <div className="grid grid-cols-2 gap-2">
                      <div className="rounded-lg bg-parchment-50 p-3">
                        <p className="text-xs font-medium uppercase tracking-widest text-muted-foreground mb-0.5">
                          Rate
                        </p>
                        <p className="text-sm font-medium">
                          {rateRange(cu.rate_min, cu.rate_max)} {cu.rate_unit}
                        </p>
                      </div>
                      {cu.phi_days != null && (
                        <div className="rounded-lg bg-parchment-50 p-3">
                          <p className="text-xs font-medium uppercase tracking-widest text-muted-foreground mb-0.5">
                            PHI
                          </p>
                          <p className="text-sm font-medium">{cu.phi_days} days</p>
                        </div>
                      )}
                      {cu.max_apps_per_season != null && (
                        <div className="rounded-lg bg-parchment-50 p-3">
                          <p className="text-xs font-medium uppercase tracking-widest text-muted-foreground mb-0.5">
                            Max Apps
                          </p>
                          <p className="text-sm font-medium">
                            <span className="text-emerald-700">
                              {usedOn.find((u) => u.crop.crop_group_id === cu.crop_group_id)
                                ?.used ?? 0}
                            </span>
                            <span className="text-muted-foreground"> / </span>
                            {cu.max_apps_per_season}
                          </p>
                        </div>
                      )}
                      {cu.min_interval_days != null && (
                        <div className="rounded-lg bg-parchment-50 p-3">
                          <p className="text-xs font-medium uppercase tracking-widest text-muted-foreground mb-0.5">
                            Min Interval
                          </p>
                          <p className="text-sm font-medium">{cu.min_interval_days} days</p>
                        </div>
                      )}
                    </div>
                    {cu.growth_stage_restrictions && (
                      <p className="text-xs text-muted-foreground italic leading-relaxed">
                        {cu.growth_stage_restrictions}
                      </p>
                    )}
                    {cu.restrictions_text && (
                      <details className="text-xs text-muted-foreground">
                        <summary className="cursor-pointer font-medium text-emerald-700 hover:text-emerald-800 transition-colors">
                          View full restrictions
                        </summary>
                        <p className="mt-2 pl-3 border-l-2 border-emerald-200 leading-relaxed">
                          {cu.restrictions_text}
                        </p>
                      </details>
                    )}
                    <DoseCalculator
                      rateMin={cu.rate_min}
                      rateMax={cu.rate_max}
                      rateUnit={cu.rate_unit}
                    />
                  </div>
                </details>
              );
            })}
          </div>
        </details>
      )}

      {/* Full Product Label — searchable embedded */}
      <details open className="group/section">
        <summary className="flex items-center justify-between mb-3 cursor-pointer list-none [&::-webkit-details-marker]:hidden select-none">
          <SectionHeader title="Product label" />
          <ChevronDown className="w-4 h-4 text-muted-foreground transition-transform group-open/section:rotate-180" />
        </summary>
        <LabelViewer productId={productId} />
      </details>
    </PageShell>
  );
}

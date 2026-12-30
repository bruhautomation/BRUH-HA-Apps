import type { Product } from '@/lib/database.types';

type Ingredients = Map<number, Array<{ name: string }>> | Record<number, Array<{ name: string }>>;

const words = (brand: string): string[] =>
  brand.toLowerCase().match(/[a-z0-9]+(?:['’-][a-z0-9]+)*/g) ?? [];

/** A product's active ingredients as one key, whether the catalog keeps a pair
 *  as two rows or as one ("Pyraclostrobin + Boscalid"). Empty when unknown. */
function activesOf(id: number, ingredients: Ingredients): string {
  const list = ingredients instanceof Map ? ingredients.get(id) : ingredients[id];
  return (list ?? [])
    .flatMap((i) => i.name.toLowerCase().split('+'))
    .map((n) => n.trim())
    .sort()
    .join('+');
}

/**
 * The products in stock that a product might be a mistake for: the same active
 * ingredients, every one, AND a name in which one leads with a word the other
 * has ("Sevin Concentrate", "GardenTech Sevin Concentrate"). Never by the name
 * alone: two products of one brand can hold different actives, and a spray's
 * days to harvest come from the product it names. Only ever offered to a person.
 */
export function similarInStock<P extends Pick<Product, 'id' | 'brand'>>(
  product: P,
  stocked: ReadonlySet<number>,
  products: P[],
  ingredients: Ingredients
): P[] {
  const actives = activesOf(product.id, ingredients);
  if (!actives) return [];
  const mine = words(product.brand);
  return products.filter((p) => {
    if (p.id === product.id || !stocked.has(p.id)) return false;
    if (activesOf(p.id, ingredients) !== actives) return false;
    const theirs = words(p.brand);
    return theirs.includes(mine[0]) || mine.includes(theirs[0]);
  });
}

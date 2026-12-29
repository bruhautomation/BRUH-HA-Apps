/**
 * Pure helpers for product visuals — safe to import from BOTH server and client
 * components (no "use client"). Keep the React component in product-avatar.tsx.
 */

import type { ActiveIngredient } from '@/lib/database.types';
import { isCombination } from '@/lib/resistance-groups';

export type AvatarType = 'fungicide' | 'insecticide' | 'herbicide' | 'bactericide' | 'combo';

/** Pick the avatar type from a product's ingredients. */
export function avatarTypeFor(
  ingredients: ReadonlyArray<Pick<ActiveIngredient, 'name' | 'type'>>
): AvatarType {
  if (isCombination(ingredients)) return 'combo';
  const t = ingredients[0]?.type;
  if (t === 'fungicide' || t === 'insecticide' || t === 'herbicide' || t === 'bactericide')
    return t;
  return 'combo';
}

'use client';

import { useEffect } from 'react';
import { adoptLocalGallons } from '@/lib/use-sprayer-gallons';

/** Draws nothing: moves a tank size kept only in this browser to the server. */
export function AdoptTankSize() {
  useEffect(adoptLocalGallons, []);
  return null;
}

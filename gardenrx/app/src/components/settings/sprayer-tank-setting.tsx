'use client';

import { FlaskConical } from 'lucide-react';
import { useToast } from '@/components/ui/toast';
import { useSprayerGallons } from '@/lib/use-sprayer-gallons';

/** Sprayer tank size (gallons). Kept with the other settings on the server via
 *  useSprayerGallons, and read by the Plan Mix / crop dose math and by a spray
 *  logged from Home Assistant. Moved here from the Inventory page. */
export function SprayerTankSetting() {
  const [gallons, setGallons] = useSprayerGallons();
  const { toast } = useToast();
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
      <div className="flex items-center gap-2 rounded-xl bg-paper-2 px-3 py-2 ring-1 ring-line">
        <FlaskConical className="size-4 text-ink-3" />
        <span className="text-sm text-ink-2">Tank size</span>
        <input
          type="number"
          min={0.25}
          step={0.25}
          value={gallons}
          onChange={(e) => {
            const n = parseFloat(e.target.value);
            if (isNaN(n) || n <= 0) return;
            void setGallons(n).then((saved) => {
              if (!saved)
                toast({
                  variant: 'error',
                  title: "Couldn't save the tank size",
                  description: 'Check your connection and set it again.',
                });
            });
          }}
          className="w-16 h-8 text-right text-sm tabular-nums rounded-md ring-1 ring-line bg-card px-2 focus:outline-none focus:ring-2 focus:ring-emerald-400/50"
          aria-label="Sprayer tank size in gallons"
        />
        <span className="text-sm text-ink-3">gal</span>
      </div>
      <p className="max-w-sm text-xs text-ink-3">
        Used to size mixes (how much product per tankful) on the Plan&nbsp;Mix and crop pages, and
        for how much a logged spray takes out of stock, here and from Home Assistant.
      </p>
    </div>
  );
}

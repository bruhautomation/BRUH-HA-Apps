import { fetchWeather } from '@/lib/weather';
import { nextSprayWait } from '@/lib/spray-due';
import { NextResponse } from 'next/server';

// Dynamic: a route prerendered at build time would serve the weather for
// wherever the image was built. The reading itself is `fetchWeather`'s, the
// same one the pages show, so the top bar's pill and the page under it agree.
export const dynamic = 'force-dynamic';

export async function GET() {
  try {
    const weather = await fetchWeather();
    // With the next spray's wait, so the pill never says "good to spray" over a
    // page that says to wait. Without it the pill is the conditions alone.
    const wait = await nextSprayWait(weather).catch(() => ({ words: null }));
    return NextResponse.json({ ...weather, wait });
  } catch (error) {
    console.error('Weather fetch error:', error);
    return NextResponse.json({ error: 'Failed to fetch weather' }, { status: 500 });
  }
}

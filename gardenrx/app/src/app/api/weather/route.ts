import { fetchWeather } from '@/lib/weather';
import { NextResponse } from 'next/server';

// Dynamic: a route prerendered at build time would serve the weather for
// wherever the image was built. The reading itself is `fetchWeather`'s, the
// same one the pages show, so the top bar's pill and the page under it agree.
export const dynamic = 'force-dynamic';

export async function GET() {
  try {
    return NextResponse.json(await fetchWeather());
  } catch (error) {
    console.error('Weather fetch error:', error);
    return NextResponse.json({ error: 'Failed to fetch weather' }, { status: 500 });
  }
}

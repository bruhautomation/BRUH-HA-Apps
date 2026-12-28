import Link from 'next/link';
import { withBase } from '@/lib/base-path';
import { APP_VERSION } from '@/lib/version';

/** The header every BRUH app opens with (branding/ui/brand.css): icon, name,
    and the version, which opens the changelog. */
export function AppBrand() {
  return (
    <div className="app-brand">
      <Link href="/" className="app-brand" aria-label="BRUH Garden, Today">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={withBase('/bruh-garden.svg')} alt="" className="app-icon" />
        <span className="app-name">BRUH Garden</span>
      </Link>
      <Link href="/changelog" className="version-link" title="What's new">
        v{APP_VERSION}
      </Link>
    </div>
  );
}

import Link from 'next/link';
import { FlaskConical, Palette } from 'lucide-react';
import { fetchAppSettings } from '@/lib/queries';
import { ThemeSwitcher } from '@/components/theme-switcher';
import { SprayerTankSetting } from '@/components/settings/sprayer-tank-setting';
import { PageShell } from '@/components/ui/page-shell';
import { SectionHeader } from '@/components/ui/section-header';
import { APP_VERSION } from '@/lib/version';

export const dynamic = 'force-dynamic';

export default async function SettingsPage() {
  const settings = await fetchAppSettings();

  return (
    <PageShell width="narrow" title="Settings" meta="App preferences">
      <div className="stack">
        <div className="card panel">
          <SectionHeader
            inCard
            as="h2"
            icon={<FlaskConical className="size-4 text-leaf" />}
            title="Sprayer"
          />
          <SprayerTankSetting />
        </div>

        <div className="card panel">
          <SectionHeader
            inCard
            as="h2"
            icon={<Palette className="size-4 text-leaf" />}
            title="Appearance"
          />
          <ThemeSwitcher settings={settings} labels="all" />
        </div>

        {/* A phone has no sidebar, which is where the version is otherwise. */}
        <p className="text-xs text-ink-3">
          BRUH Garden{' '}
          <Link href="/changelog" className="underline underline-offset-2 hover:text-leaf">
            v{APP_VERSION} · changelog
          </Link>
        </p>
      </div>
    </PageShell>
  );
}

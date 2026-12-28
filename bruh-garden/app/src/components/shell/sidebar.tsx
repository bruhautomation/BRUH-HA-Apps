'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { Settings } from 'lucide-react';
import { NAV_LINKS, isActiveLink } from '@/lib/nav-links';
import { ThemeSwitcher } from '@/components/theme-switcher';
import { Clock } from '@/components/shell/clock';
import { AppBrand } from '@/components/shell/app-brand';
import type { AppSettings } from '@/lib/database.types';

export function Sidebar({ settings }: { settings: AppSettings }) {
  const pathname = usePathname();
  return (
    <aside className="sidebar">
      <div className="brand">
        <AppBrand />
        <Clock withDate className="brand-sub" />
      </div>

      <div className="nav-label">Manage</div>
      {NAV_LINKS.map((link) => {
        const { href, label, icon: Icon } = link;
        const active = isActiveLink(pathname, link);
        return (
          <Link
            key={href}
            href={href}
            className={`nav-item${active ? ' active' : ''}`}
            aria-current={active ? 'page' : undefined}
          >
            <Icon className="size-4" />
            {label}
          </Link>
        );
      })}

      <div className="sidebar-foot flex flex-col gap-3">
        <ThemeSwitcher settings={settings} />
        <div className="flex items-center justify-end gap-2">
          <Link
            href="/settings"
            aria-label="Settings"
            aria-current={pathname.startsWith('/settings') ? 'page' : undefined}
            className={`grid size-8 place-items-center rounded-md transition-colors hover:bg-paper-2 hover:text-leaf ${pathname.startsWith('/settings') ? 'text-leaf' : 'text-ink-3'}`}
          >
            <Settings className="size-4" />
          </Link>
        </div>
      </div>
    </aside>
  );
}

import { Link, usePage } from '@inertiajs/react';
import React from 'react';

const links = [
  { href: '/dashboard/', label: 'Panic' },
  { href: '/chat/', label: 'Chat' },
];

function toggleTheme() {
  const root = document.documentElement;
  root.dataset.theme = root.dataset.theme === 'light' ? 'dark' : 'light';
  try {
    localStorage.setItem('theme', root.dataset.theme);
  } catch {
    // Private browsing: the choice just is not remembered.
  }
}

export default function Layout({ children, full = false }: { children: React.ReactNode; full?: boolean }) {
  const { url } = usePage();
  const csrf = document.querySelector<HTMLMetaElement>('meta[name="csrf-token"]')?.content ?? '';

  return (
    <div className={`flex flex-col ${full ? 'h-dvh' : 'min-h-dvh'}`}>
      {/* A bottom tab bar on phones, a top bar from md up. */}
      <header className="sticky bottom-0 z-10 order-last border-t border-slate-800 bg-slate-900 pb-[env(safe-area-inset-bottom)] md:static md:order-first md:border-t-0 md:border-b">
        <nav className="mx-auto flex max-w-5xl items-center justify-around gap-1 px-2 py-1 md:justify-start md:gap-2 md:px-4 md:py-3">
          <span className="mr-auto hidden font-semibold text-emerald-400 md:block">communities_zw</span>
          {links.map((link) => (
            <Link
              key={link.href}
              href={link.href}
              className={`nav-link ${url.startsWith(link.href) ? 'bg-slate-800 text-slate-100' : ''}`}
            >
              {link.label}
            </Link>
          ))}
          <button className="nav-link" aria-label="Switch light or dark theme" onClick={toggleTheme}>
            ◐
          </button>
          <a className="nav-link" href="/account/">Account</a>
          <form method="post" action="/accounts/logout/">
            <input type="hidden" name="csrfmiddlewaretoken" value={csrf} />
            <button className="nav-link">Log out</button>
          </form>
        </nav>
      </header>
      <main className={full ? 'flex min-h-0 flex-1' : 'mx-auto w-full max-w-5xl flex-1 px-4 py-6'}>{children}</main>
    </div>
  );
}

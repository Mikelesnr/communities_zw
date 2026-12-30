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
    <div className={full ? 'flex h-dvh flex-col' : 'min-h-screen'}>
      <header className="border-b border-slate-800 bg-slate-900/80">
        <nav className="mx-auto flex max-w-5xl flex-wrap items-center gap-2 px-4 py-3">
          <span className="mr-auto font-semibold text-emerald-400">communities_zw</span>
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
      <main className={full ? 'flex min-h-0 flex-1' : 'mx-auto max-w-5xl px-4 py-6'}>{children}</main>
    </div>
  );
}

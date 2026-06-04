import type { ReactNode } from 'react';
import { Link, useLocation } from 'react-router-dom';

export function Layout({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();
  const isActive = (p: string) =>
    p === '/' ? pathname === '/' : pathname.startsWith(p);
  return (
    <div className="layout">
      <header className="topbar">
        <span className="brand">
          <span className="brand-mark" aria-hidden />
          Trading <em>ML</em> Studio
          <span className="brand-sub">v0.1 · paper</span>
        </span>
        <nav className="nav">
          <Link to="/" aria-current={isActive('/') ? 'page' : undefined}>
            Dashboard
          </Link>
          <Link to="/new" aria-current={isActive('/new') ? 'page' : undefined}>
            New Model
          </Link>
        </nav>
      </header>
      <main className="content">{children}</main>
    </div>
  );
}

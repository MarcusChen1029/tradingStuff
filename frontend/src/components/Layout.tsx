import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';

export function Layout({ children }: { children: ReactNode }) {
  return (
    <div className="layout">
      <header className="topbar">
        <span className="brand">📈 Trading ML Studio</span>
        <nav className="nav">
          <Link to="/">Dashboard</Link>
          <Link to="/new">New Model</Link>
        </nav>
      </header>
      <main className="content">{children}</main>
    </div>
  );
}

"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { ArrowUpRight, Menu, X } from "lucide-react";
import { useAuth } from "@/components/trace/AuthProvider";

const isStaticPagesBuild = process.env.NEXT_PUBLIC_TRACE_STATIC_PAGES === "true";

const mainLinks = [
  { label: "Investigate", href: "/investigate" },
  { label: "Explore reports", href: "/explore" },
  { label: "How TRACE works", href: "/how-it-works" },
  { label: "Methodology", href: "/methodology" },
];

function TraceLogo() {
  return (
    <Link href="/" className="brand-lockup" aria-label="TRACE home">
      <span className="brand-mark" aria-hidden="true">
        <svg viewBox="0 0 34 34" fill="none">
          <circle cx="17" cy="17" r="12.5" />
          <circle cx="17" cy="17" r="5.2" />
          <path d="M17 1.8v8.5M17 23.7v8.5M1.8 17h8.5M23.7 17h8.5" />
          <path d="m20.6 13.4 5.6-5.6" />
        </svg>
      </span>
      <span className="brand-wordmark">TRACE<span className="brand-period">.</span></span>
    </Link>
  );
}

export function SiteChrome({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const { user, loading, signOut } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);

  async function handleSignOut() {
    setSigningOut(true);
    await signOut();
    setAccountOpen(false);
    setSigningOut(false);
    router.push("/");
  }

  return (
    <div className="site-frame">
      <a className="skip-link" href="#main-content">Skip to content</a>
      {isStaticPagesBuild && (
        <aside className="static-edition-notice" aria-label="GitHub Pages static edition limitations">
          <strong>GitHub Pages static edition.</strong> Drafts stay in this browser. This build has no account/cloud database configuration; dynamic shared reports, AI suggestions, fact-check search, and admin APIs need server-backed services.
        </aside>
      )}
      <header className="site-header">
        <div className="site-header-inner">
          <TraceLogo />
          <nav className="desktop-nav" aria-label="Main navigation">
            {mainLinks.map((item) => (
              <Link
                className={`nav-link${path === item.href || path.startsWith(`${item.href}/`) ? " active" : ""}`}
                key={item.href}
                href={item.href}
              >
                {item.label}
              </Link>
            ))}
          </nav>
          <div className="header-actions">
            {loading ? (
              <span className="header-skeleton" aria-label="Checking account status" />
            ) : user ? (
              <div className="account-menu-wrap">
                <button
                  type="button"
                  className="account-trigger"
                  aria-expanded={accountOpen}
                  onClick={() => setAccountOpen((open) => !open)}
                >
                  <span className="avatar-dot">{(user.email?.[0] ?? "T").toUpperCase()}</span>
                  <span className="account-trigger-label">Workspace</span>
                </button>
                {accountOpen && (
                  <div className="account-dropdown">
                    <Link href="/dashboard" onClick={() => setAccountOpen(false)}>Dashboard</Link>
                    <Link href="/history" onClick={() => setAccountOpen(false)}>Investigation history</Link>
                    <Link href="/saved" onClick={() => setAccountOpen(false)}>Saved reports</Link>
                    <Link href="/profile" onClick={() => setAccountOpen(false)}>Profile</Link>
                    <Link href="/settings" onClick={() => setAccountOpen(false)}>Account settings</Link>
                    <button type="button" onClick={handleSignOut} disabled={signingOut}>
                      {signingOut ? "Signing out…" : "Sign out"}
                    </button>
                  </div>
                )}
              </div>
            ) : (
              <>
                <Link className="nav-signin" href="/login">Sign in</Link>
                <Link className="button button-dark button-small header-cta" href="/investigate">
                  Start an investigation <ArrowUpRight size={15} />
                </Link>
              </>
            )}
            <button
              type="button"
              className="mobile-menu-toggle"
              aria-label={menuOpen ? "Close navigation" : "Open navigation"}
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen((open) => !open)}
            >
              {menuOpen ? <X size={20} /> : <Menu size={20} />}
            </button>
          </div>
        </div>
        {menuOpen && (
          <div className="mobile-nav-panel">
            <nav aria-label="Mobile navigation">
              {mainLinks.map((item) => (
                <Link key={item.href} href={item.href} onClick={() => setMenuOpen(false)}>
                  {item.label}
                </Link>
              ))}
              <Link href="/about" onClick={() => setMenuOpen(false)}>About TRACE</Link>
              {user ? (
                <>
                  <Link href="/dashboard" onClick={() => setMenuOpen(false)}>My workspace</Link>
                  <button type="button" onClick={handleSignOut}>Sign out</button>
                </>
              ) : (
                <>
                  <Link href="/login" onClick={() => setMenuOpen(false)}>Sign in</Link>
                  <Link className="mobile-nav-cta" href="/signup" onClick={() => setMenuOpen(false)}>Create an account</Link>
                </>
              )}
            </nav>
          </div>
        )}
      </header>

      <main id="main-content">{children}</main>

      <footer className="site-footer">
        <div className="footer-main">
          <div className="footer-brand-block">
            <TraceLogo />
            <p>Understand what you&apos;re seeing.<br />Follow the evidence.</p>
            <span className="footer-independent"><span /> Independent by design</span>
          </div>
          <div className="footer-links-grid">
            <div>
              <p className="footer-label">Investigate</p>
              <Link href="/investigate">Start an investigation</Link>
              <Link href="/explore">Explore reports</Link>
              <Link href="/how-it-works">How it works</Link>
            </div>
            <div>
              <p className="footer-label">Trust &amp; method</p>
              <Link href="/methodology">Methodology</Link>
              <Link href="/faq">FAQ</Link>
              <Link href="/privacy">Privacy policy</Link>
              <Link href="/terms">Terms of service</Link>
            </div>
            <div>
              <p className="footer-label">About TRACE</p>
              <Link href="/about">About</Link>
              <Link href="/founder">Founder</Link>
              <Link href="/contact">Contact</Link>
              <Link href="/dashboard">Workspace</Link>
            </div>
          </div>
        </div>
        <div className="footer-bottom">
          <span>© {new Date().getFullYear()} TRACE. The name is provisional; trademark and domain availability have not been checked.</span>
          <span>Founded and created by <Link href="/founder">Olaniyan Samuel Akorede</Link></span>
          <span className="footer-tagline">Evidence before certainty.</span>
        </div>
      </footer>
    </div>
  );
}

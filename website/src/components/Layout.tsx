import { type ReactNode, useEffect, useRef, useState } from "react";
import { NavLink, Link, useLocation } from "react-router-dom";
import Lenis from "lenis";
import {
  Activity,
  BarChart3,
  Cpu,
  FileCheck2,
  Home,
  Settings,
  X
} from "lucide-react";

const NAV_ITEMS = [
  { to: "/", label: "Overview", mobileLabel: "Overview", icon: Home, end: true },
  { to: "/simulator", label: "Simulator", mobileLabel: "Simulate", icon: Activity, end: false },
  { to: "/benchmarks", label: "Benchmarks", mobileLabel: "Models", icon: BarChart3, end: false },
  { to: "/hardware", label: "Hardware", mobileLabel: "Hardware", icon: Cpu, end: false },
  { to: "/evidence", label: "Evidence", mobileLabel: "Evidence", icon: FileCheck2, end: false }
] as const;

interface LayoutProps {
  children: ReactNode;
  modalOpen?: boolean;
  announcement?: string;
}

export function Layout({ children, modalOpen = false, announcement = "" }: LayoutProps) {
  const location = useLocation();
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [reducedMotionPref, setReducedMotionPref] = useState<"system" | "reduced">("system");
  const [auditMode, setAuditMode] = useState(false);
  const [navPill, setNavPill] = useState({ left: 4, width: 84, ready: false });
  const navRef = useRef<HTMLElement | null>(null);
  const settingsRef = useRef<HTMLDialogElement | null>(null);
  const shellRef = useRef<HTMLDivElement | null>(null);
  const lenisRef = useRef<Lenis | null>(null);

  const anyDialogOpen = settingsOpen || modalOpen;

  // Slide active pill smoothly inside the glass top navigation bar
  useEffect(() => {
    const updatePill = () => {
      const nav = navRef.current;
      if (!nav) return;
      const active = nav.querySelector<HTMLAnchorElement>("a.is-active");
      if (!active) return;
      setNavPill({ left: active.offsetLeft, width: active.offsetWidth, ready: true });
    };
    const id = window.requestAnimationFrame(updatePill);
    window.addEventListener("resize", updatePill);
    return () => {
      window.cancelAnimationFrame(id);
      window.removeEventListener("resize", updatePill);
    };
  }, [location.pathname]);

  // Hydrate user preferences cleanly inside useEffect (zero SSR mismatch)
  useEffect(() => {
    try {
      const savedMotion = window.localStorage.getItem("chiron.motion");
      if (savedMotion === "reduced" || savedMotion === "system") {
        setReducedMotionPref(savedMotion);
      }
      const savedAudit = window.localStorage.getItem("chiron.audit");
      if (savedAudit === "true") setAuditMode(true);
    } catch {
      // Ignore storage access errors in private contexts
    }
  }, []);

  useEffect(() => {
    document.documentElement.dataset.motion = reducedMotionPref;
    try {
      window.localStorage.setItem("chiron.motion", reducedMotionPref);
    } catch {
      // Ignore quota/security errors
    }
  }, [reducedMotionPref]);

  useEffect(() => {
    document.documentElement.dataset.audit = auditMode ? "true" : "false";
    try {
      window.localStorage.setItem("chiron.audit", String(auditMode));
    } catch {
      // Ignore quota/security errors
    }
  }, [auditMode]);

  // Lenis smooth scroll lifecycle with reduced-motion + dialog scroll isolation
  useEffect(() => {
    const prefersReduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (prefersReduced || reducedMotionPref === "reduced" || anyDialogOpen) {
      lenisRef.current?.destroy();
      lenisRef.current = null;
      return;
    }

    const lenis = new Lenis({
      duration: 0.9,
      easing: (t) => 1 - Math.pow(1 - t, 3),
      touchMultiplier: 1.5
    });
    lenisRef.current = lenis;

    let rafId = 0;
    const raf = (time: number) => {
      lenis.raf(time);
      rafId = window.requestAnimationFrame(raf);
    };
    rafId = window.requestAnimationFrame(raf);

    return () => {
      window.cancelAnimationFrame(rafId);
      lenis.destroy();
      lenisRef.current = null;
    };
  }, [reducedMotionPref, anyDialogOpen]);

  // Background inert isolation when dialog opens
  useEffect(() => {
    const el = shellRef.current as (HTMLDivElement & { inert?: boolean }) | null;
    if (el && "inert" in el) {
      el.inert = anyDialogOpen;
    }
  }, [anyDialogOpen]);

  // Sync native <dialog> element state
  useEffect(() => {
    const dialog = settingsRef.current;
    if (!dialog) return;
    if (settingsOpen) {
      if (!dialog.open) dialog.showModal();
    } else if (dialog.open) {
      dialog.close();
    }
  }, [settingsOpen]);

  // Scroll to top on route navigation
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "auto" });
  }, [location.pathname]);

  // BFcache hygiene: never attach unload listeners
  useEffect(() => {
    const onPageShow = () => {
      // Page restored cleanly from back/forward cache
    };
    window.addEventListener("pageshow", onPageShow);
    return () => window.removeEventListener("pageshow", onPageShow);
  }, []);

  return (
    <>
      <div className="film-grain" aria-hidden="true" />
      <div className="site-shell" ref={shellRef}>
        <a href="#main-content" className="skip-link">
          Skip to main content
        </a>

        <header className="topbar">
          <div className="topbar-inner">
            <Link to="/" className="brand-link" aria-label="Chiron home">
              <img
                src={`${import.meta.env.BASE_URL}chiron-icon.png`}
                alt=""
                width={30}
                height={30}
                className="brand-mark"
              />
              <span className="brand-text">
                <strong>CHIRON</strong>
                <span>v0.1.0</span>
              </span>
            </Link>

            <nav ref={navRef} className="nav-links" aria-label="Primary navigation" style={{ position: "relative" }}>
              <span
                aria-hidden="true"
                className="nav-sliding-pill"
                style={{
                  transform: `translateX(${navPill.left}px)`,
                  width: navPill.width,
                  opacity: navPill.ready ? 1 : 0
                }}
              />
              {NAV_ITEMS.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) => `nav-link${isActive ? " is-active" : ""}`}
                >
                  {item.label}
                </NavLink>
              ))}
            </nav>

            <div className="topbar-actions">
              <Link to="/simulator" className="btn-primary btn-sm topbar-cta">
                Run Screening
              </Link>
              <button
                type="button"
                className="icon-btn"
                aria-label="Open evaluation settings"
                onClick={() => setSettingsOpen(true)}
              >
                <Settings size={18} strokeWidth={1.75} aria-hidden="true" />
              </button>
            </div>
          </div>
        </header>

        <main id="main-content" className="page-main">
          <div key={location.pathname} className="page-transition-wrap">
            {children}
          </div>
        </main>

        <footer className="site-footer">
          <div className="footer-inner">
            <div>
              <p className="footer-title">Chiron — Pre-Operation Surgeon Readiness Screening</p>
              <p className="footer-copy">
                Acute pre-operative clinical decision-support prototype built for the STEM Egypt
                Grade 12 Semester 1 Capstone Challenge (2026–2027), Pathway C: Medical Services.
                Not a diagnostic medical device. Evaluates transient fatigue, stress, vitals, and
                hand steadiness prior to scrub. Zero raw video or continuous ECG waveforms persisted.
              </p>
            </div>
            <div>
              <p className="footer-title">Evaluation Views</p>
              <div className="footer-links">
                <Link to="/">Overview</Link>
                <Link to="/simulator">90 s Screening Simulator</Link>
                <Link to="/benchmarks">ML Benchmarks &amp; Figures</Link>
                <Link to="/hardware">Pi 4 I2C Hardware</Link>
                <Link to="/evidence">REQ-1..REQ-8 Matrix</Link>
              </div>
            </div>
            <div>
              <p className="footer-title">Privacy &amp; Data Notice</p>
              <p className="footer-copy">
                This static evaluation site uses zero tracking cookies, zero external analytics,
                and zero backend accounts. All simulator calculations run locally inside your
                browser using verified threshold configs from the Chiron repository.
              </p>
            </div>
          </div>
          <div className="footer-bottom">
            <span>Chiron — STEM Egypt Capstone Team (2026–2027)</span>
            <span>Low-voltage safe prototype (&lt;= 5.0V DC / 15W) · Zero raw biometrics stored</span>
          </div>
        </footer>

        <nav className="mobile-nav" aria-label="Mobile navigation">
          <div className="mobile-nav-grid">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    `mobile-nav-link${isActive ? " is-active" : ""}`
                  }
                >
                  <Icon size={18} strokeWidth={1.75} aria-hidden="true" />
                  <span>{item.mobileLabel}</span>
                </NavLink>
              );
            })}
          </div>
        </nav>
      </div>

      {/* Empty-mounted aria-live status announcer */}
      <div role="status" aria-live="polite" className="sr-only">
        {announcement}
      </div>

      {/* Native <dialog> Settings Modal (Gear Icon Consolidation) */}
      <dialog
        ref={settingsRef}
        className="app-dialog"
        aria-labelledby="settings-dialog-title"
        onCancel={(e) => {
          e.preventDefault();
          setSettingsOpen(false);
        }}
        onClick={(e) => {
          if (e.target === settingsRef.current) setSettingsOpen(false);
        }}
      >
        <div className="dialog-header">
          <h2 id="settings-dialog-title">Evaluation Settings</h2>
          <button
            type="button"
            className="icon-btn"
            aria-label="Close settings"
            onClick={() => setSettingsOpen(false)}
          >
            <X size={18} strokeWidth={1.75} aria-hidden="true" />
          </button>
        </div>
        <div className="dialog-body" data-lenis-prevent>
          <div>
            <p className="metric-control-label" style={{ marginBottom: 8 }}>
              Motion Preference
            </p>
            <div className="tab-strip" role="radiogroup" aria-label="Motion preference">
              <button
                type="button"
                className={`tab-btn${reducedMotionPref === "system" ? " is-active" : ""}`}
                aria-pressed={reducedMotionPref === "system"}
                onClick={() => setReducedMotionPref("system")}
              >
                System Default
              </button>
              <button
                type="button"
                className={`tab-btn${reducedMotionPref === "reduced" ? " is-active" : ""}`}
                aria-pressed={reducedMotionPref === "reduced"}
                onClick={() => setReducedMotionPref("reduced")}
              >
                Reduced Motion
              </button>
            </div>
            <p className="metric-control-hint" style={{ display: "block", marginTop: 6 }}>
              Automatically disables smooth scroll inertia and non-essential transitions.
            </p>
          </div>

          <div style={{ borderTop: "1px solid var(--border-subtle)", paddingTop: 16 }}>
            <p className="metric-control-label" style={{ marginBottom: 8 }}>
              Evidence Display Mode
            </p>
            <div className="tab-strip" role="radiogroup" aria-label="Evidence display mode">
              <button
                type="button"
                className={`tab-btn${!auditMode ? " is-active" : ""}`}
                aria-pressed={!auditMode}
                onClick={() => setAuditMode(false)}
              >
                Standard Brief
              </button>
              <button
                type="button"
                className={`tab-btn${auditMode ? " is-active" : ""}`}
                aria-pressed={auditMode}
                onClick={() => setAuditMode(true)}
              >
                Verbose Audit
              </button>
            </div>
            <p className="metric-control-hint" style={{ display: "block", marginTop: 6 }}>
              Saved strictly in local browser storage. Zero cookies or telemetry sent.
            </p>
          </div>

          <div style={{ borderTop: "1px solid var(--border-subtle)", paddingTop: 16 }}>
            <p className="metric-control-label" style={{ marginBottom: 4 }}>
              Source Verification Scope
            </p>
            <p className="footer-copy">
              All numbers reflect repository snapshot 2026-11-30 (
              <code>model_benchmarks_summary.json</code>,{" "}
              <code>measurable_requirements_verification.md</code>,{" "}
              <code>chiron_thresholds.yaml</code>, <code>hardware_pins.yaml</code>).
            </p>
          </div>
        </div>
      </dialog>
    </>
  );
}

import { useEffect } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft } from "lucide-react";

export function NotFoundPage() {
  useEffect(() => {
    document.title = "Page Not Found — Chiron";
  }, []);

  return (
    <div className="subpage-wrap">
      <section
        className="instrument-panel"
        style={{
          maxWidth: 540,
          margin: "48px auto",
          padding: 40,
          display: "flex",
          flexDirection: "column",
          gap: 16
        }}
      >
        <p className="kicker" style={{ marginBottom: 0 }}>HTTP 404</p>
        <h1 style={{ fontSize: 32 }}>View not found.</h1>
        <p className="section-desc" style={{ marginTop: 0 }}>
          The requested evaluation route does not exist. Return to the Chiron overview or jump
          into the 6-stage screening simulator.
        </p>
        <div style={{ display: "flex", gap: 12, flexWrap: "wrap", paddingTop: 6 }}>
          <Link to="/" className="btn-primary">
            <ArrowLeft size={15} aria-hidden="true" />
            Back to Overview
          </Link>
          <Link to="/simulator" className="btn-secondary">
            Open Simulator
          </Link>
        </div>
      </section>
    </div>
  );
}

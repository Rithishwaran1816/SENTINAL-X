export default function HomePage() {
  return (
    <main
      id="main-content"
      style={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        padding: "32px",
        backgroundColor: "var(--bg-obsidian)",
      }}
    >
      <div
        style={{
          maxWidth: "560px",
          width: "100%",
          border: "1px solid var(--border-hairline)",
          backgroundColor: "var(--bg-graphite)",
          padding: "32px",
          borderRadius: "var(--radius-sm)",
        }}
      >
        <p
          className="mono"
          style={{
            fontSize: "11px",
            letterSpacing: "0.14em",
            textTransform: "uppercase",
            color: "var(--accent-amber)",
            marginBottom: "12px",
          }}
        >
          Sentinel X · Milestone 1.0 · Phase 1.0.1
        </p>
        <h1 style={{ fontSize: "30px", lineHeight: 1.2, marginBottom: "12px" }}>
          Forensic Intelligence Workstation
        </h1>
        <p style={{ color: "var(--text-secondary)", fontSize: "14px" }}>
          Design system tokens, typography hierarchy, and core UI primitives are installed.
          Application shell and authenticated BFF follow in Phases 1.0.2 and 1.0.3.
        </p>
      </div>
    </main>
  );
}

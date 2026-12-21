"use client";

// Last resort when the root layout itself fails: no app styles are loaded here.
export default function GlobalError({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <html lang="en">
      <body style={{ fontFamily: "system-ui, sans-serif", background: "#07070b", color: "#ededf2", display: "grid", placeItems: "center", minHeight: "100vh", margin: 0 }}>
        <div style={{ textAlign: "center", padding: 24 }}>
          <h1 style={{ fontSize: 24, marginBottom: 8 }}>NEXUS AI couldn&apos;t load</h1>
          <p style={{ color: "#9a9aa8", marginBottom: 20 }}>Please try again in a moment.</p>
          <button onClick={reset} style={{ padding: "10px 18px", borderRadius: 8, border: 0, background: "#ededf2", color: "#07070b", cursor: "pointer" }}>
            Try again
          </button>
        </div>
      </body>
    </html>
  );
}

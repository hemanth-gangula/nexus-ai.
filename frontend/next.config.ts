import type { NextConfig } from "next";

const apiOrigin = (() => {
  try {
    return new URL(process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1").origin;
  } catch {
    return "http://localhost:8000";
  }
})();
const isDev = process.env.NODE_ENV !== "production";

// Content-Security-Policy: scripts and styles only from this app (Next.js
// needs inline bootstrapping; Plotly needs eval), network calls only to this
// app and the API.
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline' 'unsafe-eval'`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  `connect-src 'self' ${apiOrigin}${isDev ? " ws: http://localhost:* http://127.0.0.1:* http://[::1]:*" : ""}`,
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "object-src 'none'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: csp },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
  ...(isDev ? [] : [{ key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" }]),
];

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // Self-contained server bundle for the production Docker image.
  output: "standalone",
  poweredByHeader: false,
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
  // The dev-mode "Static route" (appIsrStatus) badge renders in the
  // bottom-left corner of the viewport and was found to intercept clicks on
  // the sidebar's sign-out button, which lives in the same corner - a real,
  // reproducible UI conflict (confirmed via Playwright: "<nextjs-portal>
  // intercepts pointer events"). It never appears in production builds, so
  // disabling it here has no effect on deployed behavior. (devIndicators in
  // this Next.js version takes an options object, not a boolean - `false`
  // alone is silently rejected with a config warning.)
  devIndicators: {
    buildActivity: false,
    appIsrStatus: false,
  },
};

export default nextConfig;

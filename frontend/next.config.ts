import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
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

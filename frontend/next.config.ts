import type { NextConfig } from "next";

// Where FastAPI runs. Only the Next.js server reads this, never the browser.
const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  // Browser calls /api/... on our own domain; Next.js forwards it to FastAPI.
  // Same origin for the browser, so no CORS between frontend and backend.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${BACKEND_URL}/:path*` }];
  },
};

export default nextConfig;

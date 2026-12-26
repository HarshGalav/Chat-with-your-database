import type { NextConfig } from "next";

// The browser only ever talks to this app. /api/* is proxied to FastAPI, so the session
// cookie is first-party and no CORS setup is needed.
// Read at build time. On Vercel a missing API_URL would silently proxy to localhost, so fail the build.
if (process.env.VERCEL && !process.env.API_URL) throw new Error("Set API_URL to the API's public URL");
const API_URL = process.env.API_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/:path*` }];
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;

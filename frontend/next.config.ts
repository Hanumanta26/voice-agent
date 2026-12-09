import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Authorization codes and state arrive in the callback query string.
  logging: { incomingRequests: { ignore: [/\/api\/auth\/google\/callback/] } },
  // End-to-end tests build into their own folder so they never touch a running `next dev`.
  distDir: process.env.NEXT_DIST_DIR || ".next",
  // Self-contained server bundle for the Docker image (node server.js).
  output: "standalone",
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
};

export default nextConfig;

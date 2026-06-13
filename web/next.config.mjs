/** @type {import('next').NextConfig} */
const nextConfig = {
  // Standalone output produces a self-contained `.next/standalone/` tree the
  // Dockerfile copies into the runner stage — no node_modules in the final
  // image. Required for T033's lean production image.
  output: "standalone",
  reactStrictMode: true,
  poweredByHeader: false,
  // Forwarded by the App Router /api/submit route to the FastAPI backend
  // (T034). Defaults to in-cluster service DNS for staging; can be
  // overridden in dev with web/.env.local.
  env: {
    BACKEND_API_URL:
      process.env.BACKEND_API_URL || "http://api.crm-staging.svc.cluster.local",
  },
};

export default nextConfig;

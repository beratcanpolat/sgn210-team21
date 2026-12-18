import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";
const withNextIntl = createNextIntlPlugin("./src/i18n/request.ts");
const config: NextConfig = {
  experimental: {
    proxyClientMaxBodySize: '55mb',
  },
  async redirects() {
    return [{ source: "/", destination: "/en", permanent: false }];
  },
  async rewrites() {
    const apiOrigin = process.env.USER_API_INTERNAL_URL ?? "http://localhost:8000";
    return [{ source: "/api/v1/:path*", destination: `${apiOrigin}/api/v1/:path*` }];
  }
};
export default withNextIntl(config);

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
  },
  async headers() {
    return [
      {
        source: "/(.*)",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "SAMEORIGIN" },
          { key: "Referrer-Policy", value: "same-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
          { key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" },
          { key: "Content-Security-Policy", value: "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; frame-src 'self'; object-src 'self'; base-uri 'self'; frame-ancestors 'self'" },
        ],
      },
    ];
  }
};
export default withNextIntl(config);

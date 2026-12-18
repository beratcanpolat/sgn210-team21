import { defineRouting } from "next-intl/routing";
export const routing = defineRouting({
  locales: ["en", "tr"],
  defaultLocale: "en",
  localePrefix: "always",
  // The URL is authoritative. In particular, `/` must always resolve to `/en`.
  localeDetection: false
});

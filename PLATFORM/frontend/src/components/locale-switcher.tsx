"use client";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { apiRequest, ApiError } from "../lib/api";
import { usePathname, useRouter } from "../i18n/navigation";

export function LocaleSwitcher() {
  const locale = useLocale() as "en" | "tr";
  const t = useTranslations("Language");
  const pathname = usePathname();
  const router = useRouter();
  const [error, setError] = useState("");
  const [changing, setChanging] = useState(false);

  async function changeLocale(next: "en" | "tr") {
    if (next === locale || changing) return;
    setChanging(true);
    setError("");
    if (typeof document !== "undefined" && document.cookie.includes("platform_csrf=")) {
      try {
        await apiRequest("/users/me/language", locale, { method: "PATCH", body: { preferred_locale: next } });
      } catch (cause) {
        if (!(cause instanceof ApiError && cause.status === 401)) {
          setError(t("saveFailed"));
          setChanging(false);
          return;
        }
      }
    }
    router.replace(pathname, { locale: next });
    setChanging(false);
  }

  return (
    <span>
      <label>
        {t("label")} {" "}
        <select
          aria-label={t("label")}
          value={locale}
          disabled={changing}
          onChange={(event) => void changeLocale(event.target.value as "en" | "tr")}
        >
          <option value="en">{t("english")}</option>
          <option value="tr">{t("turkish")}</option>
        </select>
      </label>
      {error && <span role="status" className="small">{error}</span>}
    </span>
  );
}

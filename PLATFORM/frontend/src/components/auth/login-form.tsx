"use client";
import { useLocale, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { Link, useRouter } from "../../i18n/navigation";
import { AUTH_STATE_CHANGED_EVENT, ApiError, apiRequest } from "../../lib/api";

export function LoginForm() {
  const locale = useLocale() as "en" | "tr";
  const t = useTranslations("Auth");
  const common = useTranslations("Common");
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError("");
    const values = new FormData(event.currentTarget);
    try {
      await apiRequest("/auth/login", locale, {method:"POST",body:{email:values.get("email"),password:values.get("password")}});
      try {
        await apiRequest("/auth/session", locale);
      } catch {
        setError(t("sessionCookieFailed"));
        return;
      }
      window.dispatchEvent(new Event(AUTH_STATE_CHANGED_EVENT));
      router.replace("/profile", {locale});
    } catch (cause) {
      if (cause instanceof ApiError && cause.code === "email_unverified") setError(t("unverified"));
      else setError(cause instanceof ApiError ? cause.message : common("errorFallback"));
    } finally { setBusy(false); }
  }

  async function demoLogin() {
    setBusy(true); setError("");
    try {
      await apiRequest("/auth/demo-login", locale, { method: "POST" });
      await apiRequest("/auth/session", locale);
      window.dispatchEvent(new Event(AUTH_STATE_CHANGED_EVENT));
      router.replace("/diagnosis", { locale });
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : common("errorFallback"));
    } finally { setBusy(false); }
  }

  return <section className="auth-card" aria-labelledby="login-title">
    <h1 id="login-title">{t("loginTitle")}</h1><p className="lead">{t("loginIntro")}</p>
    <form onSubmit={submit}>
      <div className="field"><label htmlFor="email">{t("email")}</label><input id="email" name="email" type="email" autoComplete="username" required /></div>
      <div className="field"><label htmlFor="password">{t("password")}</label><input id="password" name="password" type="password" autoComplete="current-password" required /></div>
      {error && <p className="status-message error" role="alert">{error}</p>}
      <div className="form-actions"><button type="submit" disabled={busy}>{busy ? common("working") : t("loginButton")}</button><Link href="/forgot-password">{t("forgotPassword")}</Link></div>
    </form>
    <p className="link-row">{t("noAccount")} <Link href="/register">{t("createAccount")}</Link></p>
    <div className="form-actions">
      <button type="button" className="button-secondary" onClick={() => void demoLogin()} disabled={busy}>{busy ? common("working") : t("demoLogin")}</button>
    </div>
    <p className="small">{t("demoLoginNotice")}</p>
    {error === t("unverified") && <Link href="/verify-email">{t("verifyLink")}</Link>}
  </section>;
}

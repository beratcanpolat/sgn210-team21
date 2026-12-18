"use client";
import { useLocale, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { Link, useRouter } from "../../i18n/navigation";
import { apiRequest, ApiError, AUTH_STATE_CHANGED_EVENT } from "../../lib/api";

export function VerifyForm() {
  const locale = useLocale() as "en" | "tr";
  const t = useTranslations("Auth");
  const common = useTranslations("Common");
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError("");
    const values = new FormData(event.currentTarget);
    try {
      await apiRequest("/auth/email-verification/confirm", locale, { method: "POST", body: { email: values.get("email"), code: values.get("code") } });
      try {
        await apiRequest("/auth/session", locale);
      } catch {
        setError(t("sessionCookieFailed"));
        return;
      }
      window.dispatchEvent(new Event(AUTH_STATE_CHANGED_EVENT));
      setSuccess(true);
      router.replace("/profile", { locale });
    } catch (cause) { setError(cause instanceof ApiError ? cause.message : common("errorFallback")); }
    finally { setBusy(false); }
  }

  async function resend(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError("");
    const values = new FormData(event.currentTarget);
    try { await apiRequest("/auth/email-verification/resend", locale, { method: "POST", body: { email: values.get("resend_email") } }); }
    catch (cause) { setError(cause instanceof ApiError ? cause.message : common("errorFallback")); }
    finally { setBusy(false); }
  }

  return <section className="auth-card" aria-labelledby="verify-title">
    <h1 id="verify-title">{t("verifyTitle")}</h1><p className="lead">{t("verifyIntro")}</p>
    <a className="button secondary" href="http://localhost:8025" target="_blank" rel="noreferrer">{t("mailpitLink")}</a>
    {success && <p className="status-message success" role="status">{t("verifySuccess")}</p>}
    <form onSubmit={submit}>
      <div className="field"><label htmlFor="email">{t("email")}</label><input id="email" name="email" type="email" required autoComplete="email" /></div>
      <div className="field"><label htmlFor="code">{t("code")}</label><input id="code" name="code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" minLength={6} maxLength={6} required aria-describedby="code-hint" /><small id="code-hint">{t("codeHint")}</small></div>
      {error && <p className="status-message error" role="alert">{error}</p>}
      <button type="submit" disabled={busy}>{busy ? common("working") : t("verifyButton")}</button>
    </form>
    <form onSubmit={resend} className="form-actions">
      <div className="field"><label htmlFor="resend_email">{t("email")}</label><input id="resend_email" name="resend_email" type="email" required autoComplete="email" /></div>
      <button className="secondary" type="submit" disabled={busy}>{t("resendButton")}</button>
    </form>
    <p className="muted">{t("resendNotice")}</p><Link href="/login">{t("signIn")}</Link>
  </section>;
}

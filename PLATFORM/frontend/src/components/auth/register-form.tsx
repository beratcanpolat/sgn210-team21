"use client";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent } from "react";
import { Link } from "../../i18n/navigation";
import { apiRequest, ApiError } from "../../lib/api";

type Notice = { id: string; version: string; locale: "en" | "tr"; content: string; content_sha256: string };

export function RegisterForm() {
  const locale = useLocale() as "en" | "tr";
  const t = useTranslations("Auth");
  const common = useTranslations("Common");
  const [notice, setNotice] = useState<Notice | null>(null);
  const [noticeError, setNoticeError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(false);

  useEffect(() => {
    let mounted = true;
    apiRequest<Notice>(`/privacy/notices/current?locale=${locale}`, locale)
      .then((value) => { if (mounted) setNotice(value); })
      .catch(() => { if (mounted) setNoticeError(true); });
    return () => { mounted = false; };
  }, [locale]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    const form = new FormData(event.currentTarget);
    if (form.get("password") !== form.get("password_confirmation")) {
      setError(t("passwordMismatch"));
      return;
    }
    if (!notice) return;
    setBusy(true);
    try {
      await apiRequest("/auth/register", locale, { method: "POST", body: {
        full_name: form.get("full_name"), email: form.get("email"), password: form.get("password"),
        password_confirmation: form.get("password_confirmation"), preferred_locale: locale,
        privacy_notice_id: notice.id, privacy_notice_hash: notice.content_sha256, privacy_notice_acknowledged: form.get("privacy_ack") === "on",
      } });
      setSuccess(true);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : common("errorFallback"));
    } finally { setBusy(false); }
  }

  return (
    <section className="auth-card" aria-labelledby="register-title">
      <h1 id="register-title">{t("registerTitle")}</h1>
      <p className="lead">{t("registerIntro")}</p>
      {success ? <div className="status-message success" role="status">
        <p>{t("registrationSuccess")}</p>
        <div className="link-row"><Link className="button" href="/verify-email">{t("verifyLink")}</Link><a className="button secondary" href="http://localhost:8025" target="_blank" rel="noreferrer">{t("mailpitLink")}</a></div>
      </div> : <form onSubmit={submit}>
        <div className="field"><label htmlFor="full_name">{t("fullName")}</label><input id="full_name" name="full_name" autoComplete="name" required minLength={1} maxLength={120} /></div>
        <div className="field"><label htmlFor="email">{t("email")}</label><input id="email" name="email" type="email" autoComplete="email" required maxLength={320} /></div>
        <div className="field"><label htmlFor="password">{t("password")}</label><input id="password" name="password" type="password" autoComplete="new-password" required minLength={12} maxLength={128} aria-describedby="password-hint" /><small id="password-hint">{t("passwordHint")}</small></div>
        <div className="field"><label htmlFor="password_confirmation">{t("confirmPassword")}</label><input id="password_confirmation" name="password_confirmation" type="password" autoComplete="new-password" required minLength={12} maxLength={128} /></div>
        <div className="field"><h2>{t("privacyNoticeTitle")}</h2>{notice ? <div className="notice-box" tabIndex={0} aria-label={t("privacyNoticeTitle")}>{notice.content}</div> : <p className={noticeError ? "status-message error" : "muted"} role={noticeError ? "alert" : "status"}>{noticeError ? t("noticeLoadError") : t("noticeLoading")}</p>}</div>
        <label className="checkbox-row"><input type="checkbox" name="privacy_ack" required /><span>{t("acknowledgement")}</span></label>
        {error && <p className="status-message error" role="alert">{error}</p>}
        <div className="form-actions"><button type="submit" disabled={busy || !notice}>{busy ? common("working") : t("registerButton")}</button></div>
      </form>}
      <p className="link-row">{t("existingAccount")} <Link href="/login">{t("signIn")}</Link></p>
    </section>
  );
}

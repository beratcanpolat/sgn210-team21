"use client";
import { useLocale, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { Link } from "../../i18n/navigation";
import { ApiError, apiRequest } from "../../lib/api";

export function ResetPasswordForm() {
  const locale=useLocale() as "en"|"tr";const t=useTranslations("Auth");const common=useTranslations("Common");
  const [busy,setBusy]=useState(false);const [error,setError]=useState("");const [success,setSuccess]=useState(false);
  async function submit(event:FormEvent<HTMLFormElement>){event.preventDefault();setBusy(true);setError("");const data=new FormData(event.currentTarget);if(data.get("new_password")!==data.get("password_confirmation")){setError(t("passwordMismatch"));setBusy(false);return;}try{await apiRequest("/auth/password-reset/confirm",locale,{method:"POST",body:{email:data.get("email"),reset_code:data.get("reset_code"),new_password:data.get("new_password"),password_confirmation:data.get("password_confirmation")}});setSuccess(true);}catch(cause){setError(cause instanceof ApiError?cause.message:common("errorFallback"));}finally{setBusy(false);}}
  return <section className="auth-card" aria-labelledby="reset-title"><h1 id="reset-title">{t("resetTitle")}</h1><p className="lead">{t("resetIntro")}</p>{success?<div className="status-message success" role="status">{t("resetSuccess")}<p><Link href="/login">{t("backLogin")}</Link></p></div>:<form onSubmit={submit}>
    <div className="field"><label htmlFor="email">{t("email")}</label><input id="email" name="email" type="email" required autoComplete="email" /></div>
    <div className="field"><label htmlFor="reset_code">{t("resetCode")}</label><input id="reset_code" name="reset_code" autoComplete="one-time-code" required minLength={32} maxLength={200} /></div>
    <div className="field"><label htmlFor="new_password">{t("newPassword")}</label><input id="new_password" name="new_password" type="password" autoComplete="new-password" required minLength={12} maxLength={128} /></div>
    <div className="field"><label htmlFor="password_confirmation">{t("confirmPassword")}</label><input id="password_confirmation" name="password_confirmation" type="password" autoComplete="new-password" required minLength={12} maxLength={128} /></div>
    {error&&<p className="status-message error" role="alert">{error}</p>}<button disabled={busy}>{busy?common("working"):t("resetButton")}</button>
  </form>}<p className="link-row"><Link href="/login">{t("backLogin")}</Link></p></section>;
}

"use client";
import { useLocale, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { Link } from "../../i18n/navigation";
import { ApiError, apiRequest } from "../../lib/api";

export function ForgotPasswordForm() {
  const locale = useLocale() as "en" | "tr";
  const t = useTranslations("Auth"); const common = useTranslations("Common");
  const [busy,setBusy]=useState(false); const [error,setError]=useState(""); const [sent,setSent]=useState(false);
  async function submit(event:FormEvent<HTMLFormElement>){event.preventDefault();setBusy(true);setError("");const data=new FormData(event.currentTarget);try{await apiRequest("/auth/password-reset/request",locale,{method:"POST",body:{email:data.get("email")}});setSent(true);}catch(cause){setError(cause instanceof ApiError?cause.message:common("errorFallback"));}finally{setBusy(false);}}
  return <section className="auth-card" aria-labelledby="forgot-title"><h1 id="forgot-title">{t("forgotTitle")}</h1><p className="lead">{t("forgotIntro")}</p>
    {sent&&<div className="status-message success" role="status">{t("resetRequestSuccess")}<p><Link href="/reset-password">{t("resetTitle")}</Link></p></div>}
    <form onSubmit={submit}><div className="field"><label htmlFor="email">{t("email")}</label><input id="email" name="email" type="email" required autoComplete="email" /></div>{error&&<p className="status-message error" role="alert">{error}</p>}<button disabled={busy}>{busy?common("working"):t("sendReset")}</button></form>
    <p className="link-row"><Link href="/login">{t("backLogin")}</Link></p>
  </section>;
}

"use client";
import { useLocale, useTranslations } from "next-intl";
import { useRouter } from "../../i18n/navigation";
import { useEffect, useState } from "react";
import { ApiError, apiRequest } from "../../lib/api";

type Profile = {id:string;email:string;full_name:string;preferred_locale:"en"|"tr";status:string;email_verified:boolean;roles:string[]};
type SessionItem = {id:string;created_at:string;last_seen_at:string|null;expires_at:string;ip_prefix:string|null;current:boolean};
type PrivacyItem = {id:string;request_type:string;status:string;requested_at:string;completed_at:string|null};

export function ProfilePanel(){
 const locale=useLocale() as "en"|"tr";const t=useTranslations("Profile");const common=useTranslations("Common");const router=useRouter();
 const [profile,setProfile]=useState<Profile|null>(null);const [sessions,setSessions]=useState<SessionItem[]>([]);const [requests,setRequests]=useState<PrivacyItem[]>([]);const [error,setError]=useState("");const [message,setMessage]=useState("");const [busy,setBusy]=useState(false);
 async function load(){try{const data=await apiRequest<{user:Profile}>("/auth/session",locale);setProfile(data.user);const [sessionData,requestData]=await Promise.all([apiRequest<{sessions:SessionItem[]}>("/users/me/sessions",locale),apiRequest<{requests:PrivacyItem[]}>("/users/me/privacy-requests",locale)]);setSessions(sessionData.sessions);setRequests(requestData.requests);}catch(cause){if(cause instanceof ApiError&&cause.status===401){router.replace("/login",{locale});return;}setError(cause instanceof ApiError?cause.message:common("errorFallback"));}}
 useEffect(()=>{void load();},[locale]);
 async function signOut(){setBusy(true);try{await apiRequest("/auth/logout",locale,{method:"POST"});router.replace("/login",{locale});}catch(cause){setError(cause instanceof ApiError?cause.message:common("errorFallback"));}finally{setBusy(false);}}
 async function signOutAll(){setBusy(true);setError("");try{await apiRequest("/auth/logout-all",locale,{method:"POST"});router.replace("/login",{locale});}catch(cause){setError(cause instanceof ApiError?cause.message:common("errorFallback"));}finally{setBusy(false);}}
 async function revoke(id:string,current:boolean){setBusy(true);setError("");try{await apiRequest(`/users/me/sessions/${id}`,locale,{method:"DELETE"});if(current){router.replace("/login",{locale});return;}setMessage(t("sessionRevoked"));await load();}catch(cause){setError(cause instanceof ApiError?cause.message:common("errorFallback"));}finally{setBusy(false);}}
 async function createPrivacyRequest(request_type:"access"|"account_closure"){setBusy(true);setError("");try{await apiRequest("/users/me/privacy-requests",locale,{method:"POST",body:{request_type}});setMessage(t("requestSent"));await load();}catch(cause){setError(cause instanceof ApiError?cause.message:common("errorFallback"));}finally{setBusy(false);}}
 function date(value:string|null){if(!value)return "—";return new Intl.DateTimeFormat(locale,{dateStyle:"medium",timeStyle:"short"}).format(new Date(value));}
 const requestLabels:Record<string,string>={access:t("requestAccessLabel"),correction:t("requestCorrectionLabel"),deletion:t("requestDeletionLabel"),account_closure:t("requestClosureLabel"),other:t("requestOtherLabel")};
 const statusLabels:Record<string,string>={received:t("requestReceived"),in_review:t("requestInReview"),completed:t("requestCompleted"),declined:t("requestDeclined")};
 if(!profile&&!error)return <div className="auth-card" role="status">{t("loading")}</div>;
 if(error&&!profile)return <div className="auth-card"><p role="alert" className="status-message error">{error}</p></div>;
 if(!profile)return null;
 return <section className="page-wrap"><div className="inline"><div><h1>{t("title")}</h1><p className="muted">{profile.email}</p></div><button className="secondary" onClick={()=>void signOut()} disabled={busy}>{t("signOut")}</button></div>
  {error&&<p className="status-message error" role="alert">{error}</p>}{message&&<p className="status-message success" role="status">{message}</p>}
  <div className="profile-grid">
   <section className="panel"><h2>{t("title")}</h2><dl><dt>{t("name")}</dt><dd>{profile.full_name}</dd><dt>{t("email")}</dt><dd>{profile.email}</dd><dt>{t("verified")}</dt><dd>{profile.email_verified?"✓":"—"}</dd><dt>{t("accountStatus")}</dt><dd>{profile.status=== "active"?t("active"):profile.status=== "suspended"?t("suspended"):profile.status=== "closed"?t("closed"):t("pendingEmail")}</dd><dt>{t("locale")}</dt><dd>{profile.preferred_locale.toUpperCase()}</dd></dl><p className="small">{t("notLegal")}</p></section>
   <section className="panel"><h2>{t("sessions")}</h2>{sessions.length===0?<p className="muted">{t("noSessions")}</p>:sessions.map((item)=><article className="session-row" key={item.id}><div className="inline"><strong>{item.current?t("currentSession"):t("sessions")}</strong>{!item.current&&<button className="secondary" disabled={busy} onClick={()=>void revoke(item.id,item.current)}>{t("revoke")}</button>}</div><span className="small">{t("created")}: {date(item.created_at)} · {t("lastSeen")}: {date(item.last_seen_at)}</span><span className="small">{t("expires")}: {date(item.expires_at)} · {t("ipPrefix")}: {item.ip_prefix??"—"}</span></article>)}<button className="secondary" onClick={()=>void signOutAll()} disabled={busy}>{t("revokeAll")}</button></section>
   <section className="panel"><h2>{t("privacyRequests")}</h2><div className="form-actions"><button className="secondary" disabled={busy} onClick={()=>void createPrivacyRequest("access")}>{t("requestAccess")}</button><button className="secondary" disabled={busy} onClick={()=>void createPrivacyRequest("account_closure")}>{t("requestDeletion")}</button></div>{requests.map(item=><p className="session-row" key={item.id}><strong>{t("requestType")}: {requestLabels[item.request_type]??item.request_type}</strong><span>{t("status")}: {statusLabels[item.status]??item.status} · {t("requested")}: {date(item.requested_at)}</span></p>)}</section>
  </div>
 </section>;
}

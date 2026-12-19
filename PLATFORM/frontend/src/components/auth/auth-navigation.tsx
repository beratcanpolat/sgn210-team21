"use client";

import { useEffect, useRef, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { Link, useRouter } from "../../i18n/navigation";
import { apiRequest, ApiError, AUTH_STATE_CHANGED_EVENT } from "../../lib/api";

type AuthState = "checking" | "authenticated" | "anonymous" | "error";
type SessionData = { user: { roles: string[] } };

const ADMIN_NAV_ROLES = [
  "admin",
  "knowledge_reviewer",
  "knowledge_license_reviewer",
  "knowledge_safety_reviewer",
  "knowledge_security_approver",
  "knowledge_publication_approver",
  "knowledge_publisher",
];

export function AuthNavigation() {
  const locale = useLocale() as "en" | "tr";
  const t = useTranslations("Auth");
  const nav = useTranslations("Nav");
  const common = useTranslations("Common");
  const router = useRouter();
  const [state, setState] = useState<AuthState>("checking");
  const [isDemo, setIsDemo] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);
  const [logoutError, setLogoutError] = useState("");
  const [busy, setBusy] = useState(false);
  const revision = useRef(0);

  useEffect(() => {
    let mounted = true;
    const requestRevision = revision.current;
    void apiRequest<SessionData>("/auth/session", locale).then((session) => {
      if (mounted && revision.current === requestRevision) {
        setIsDemo(session.user.roles.includes("teacher"));
        setIsAdmin(session.user.roles.some((role) => ADMIN_NAV_ROLES.includes(role)));
        setState("authenticated");
      }
    }).catch((error: unknown) => {
      if (!mounted || revision.current !== requestRevision) return;
      setIsAdmin(false);
      setState(error instanceof ApiError && error.status === 401 ? "anonymous" : "error");
    });

    const handleAuthChange = () => {
      revision.current += 1;
      setLogoutError("");
      setState("checking");
      void apiRequest<SessionData>("/auth/session", locale).then((session) => {
        setIsDemo(session.user.roles.includes("teacher"));
        setIsAdmin(session.user.roles.some((role) => ADMIN_NAV_ROLES.includes(role)));
        setState("authenticated");
      }).catch((error: unknown) => {
        setIsAdmin(false);
        setState(error instanceof ApiError && error.status === 401 ? "anonymous" : "error");
      });
    };
    window.addEventListener(AUTH_STATE_CHANGED_EVENT, handleAuthChange);
    return () => {
      mounted = false;
      window.removeEventListener(AUTH_STATE_CHANGED_EVENT, handleAuthChange);
    };
  }, [locale]);

  async function logout() {
    setBusy(true);
    setLogoutError("");
    try {
      await apiRequest("/auth/logout", locale, { method: "POST" });
      revision.current += 1;
      setIsAdmin(false);
      setState("anonymous");
      router.replace("/login");
    } catch {
      setLogoutError(t("logoutFailed"));
    } finally {
      setBusy(false);
    }
  }

  if (state === "checking") return <>
    <Link href="/diagnosis">{nav("diagnosis")}</Link>
    <span role="status" className="small">{t("sessionChecking")}</span>
  </>;
  if (state === "error") return <>
    <Link href="/diagnosis">{nav("diagnosis")}</Link>
    <span role="alert" className="small">{t("sessionCheckFailed")}</span>
  </>;
  if (state === "anonymous") return <>
    <Link href="/diagnosis">{nav("diagnosis")}</Link>
    <Link href="/login">{common("login")}</Link>
    <Link href="/register">{common("register")}</Link>
  </>;

  return <>
    <Link href="/diagnosis">{nav("diagnosis")}</Link>
    {isAdmin && <Link href="/admin/knowledge">{nav("admin")}</Link>}
    {!isDemo && <Link href="/profile">{common("profile")}</Link>}
    {isDemo && <span className="small">{t("demoAccount")}</span>}
    <button type="button" onClick={() => void logout()} disabled={busy}>
      {busy ? common("working") : t("logout")}
    </button>
    {logoutError && <span role="alert" className="small">{logoutError}</span>}
  </>;
}

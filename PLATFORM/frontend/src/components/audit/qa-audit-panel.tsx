"use client";

import { useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { apiRequest } from "../../lib/api";

type AuditCheck = {
  id: string;
  name: string;
  category: string;
  passed: boolean;
  detail: string;
};

type AuditData = {
  passed: number;
  total: number;
  all_passed?: boolean;
  executed_at: string;
  duration_ms: number;
  results: AuditCheck[];
  guardrail_counts: Record<string, number>;
  zero_pii_notice: string;
};

export function QaAuditPanel() {
  const locale = useLocale() as "en" | "tr";
  const t = useTranslations("Audit");
  const [data, setData] = useState<AuditData | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function runAudit() {
    setBusy(true);
    setError("");
    try {
      const result = await apiRequest<AuditData>("/diagnoses/audit", locale);
      setData(result);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : t("loadError"));
    } finally {
      setBusy(false);
    }
  }

  const counts = data ? Object.entries(data.guardrail_counts) : [];
  const formattedTime = data
    ? new Date(data.executed_at).toLocaleTimeString(locale === "tr" ? "tr-TR" : "en-US", {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      })
    : "";

  return (
    <main className="page-shell">
      <section className="form-card">
        <div className="inline">
          <h1>{t("title")}</h1>
          <button type="button" onClick={() => void runAudit()} disabled={busy}>
            {busy ? t("running") : t("runButton")}
          </button>
        </div>
        <p className="lead">{t("intro")}</p>
        <p className="status-message info">{t("zeroPii")}</p>
        {!data && !busy && !error && (
          <p className="muted">{t("idleNotice")}</p>
        )}
        {error && <p role="alert" className="status-message error">{error}</p>}
        {data && (
          <p className={`status-message ${data.passed === data.total ? "success" : "error"}`}>
            <strong>{t("summaryPass", { passed: data.passed, total: data.total })}</strong>
            {" · "}
            <span>{t("runMeta", { time: formattedTime, ms: data.duration_ms })}</span>
          </p>
        )}
      </section>

      {data && (
        <section className="form-card review-page">
          <table>
            <thead>
              <tr>
                <th>{t("colId")}</th>
                <th>{t("colName")}</th>
                <th>{t("colCategory")}</th>
                <th>{t("colStatus")}</th>
                <th>{t("colDetail")}</th>
              </tr>
            </thead>
            <tbody>
              {data.results.map((check) => (
                <tr key={check.id}>
                  <td><code>{check.id}</code></td>
                  <td>{check.name}</td>
                  <td>{check.category}</td>
                  <td><strong>{check.passed ? t("pass") : t("fail")}</strong></td>
                  <td>{check.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {data && (
        <section className="form-card">
          <h2>{t("guardrailTitle")}</h2>
          {counts.length === 0 ? (
            <p className="muted">{t("guardrailEmpty")}</p>
          ) : (
            <div className="profile-grid">
              {counts.map(([event, value]) => (
                <div className="panel" key={event}>
                  <span className="small">{event}</span>
                  <div><strong>{value}</strong></div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </main>
  );
}

"use client";

import { useEffect, useState, type FormEvent } from "react";
import { useLocale, useTranslations } from "next-intl";
import { apiRequest, ApiError } from "../../lib/api";

type Evidence = { source_id: string; title: string; physical_page: number; label: string; excerpt: string;
  printed_page?: string | null; source_locator?: string; manifest_sha256?: string };
type Diagnosis = {
  id: string;
  fault_description: string;
  status: "answered" | "needs_human_review";
  answer: string;
  evidence: Evidence[];
  escalation_reason: string | null;
  created_at: string;
};

export function DiagnosisPanel() {
  const locale = useLocale() as "en" | "tr";
  const t = useTranslations("Diagnosis");
  const common = useTranslations("Common");
  const [printerModelCode, setPrinterModelCode] = useState("ender-3-v3-se");
  const [fault, setFault] = useState("");
  const [items, setItems] = useState<Diagnosis[]>([]);
  const [latest, setLatest] = useState<Diagnosis | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [isDemo, setIsDemo] = useState(false);

  const scenarios = [
    ["scenarioFirstLayer", "scenarioFirstLayerDescription"],
    ["scenarioFilamentNotExtruding", "scenarioFilamentNotExtrudingDescription"],
    ["scenarioUnderExtrusion", "scenarioUnderExtrusionDescription"],
    ["scenarioCloggedNozzle", "scenarioCloggedNozzleDescription"],
    ["scenarioStringing", "scenarioStringingDescription"],
    ["scenarioLayerShifting", "scenarioLayerShiftingDescription"],
    ["scenarioPoorQuality", "scenarioPoorQualityDescription"],
    ["scenarioBedLeveling", "scenarioBedLevelingDescription"],
  ] as const;

  async function load() {
    setLoading(true);
    setError("");
    try {
      const [session, data] = await Promise.all([
        apiRequest<{ user: { roles: string[] } }>("/auth/session", locale),
        apiRequest<{ items: Diagnosis[] }>("/diagnoses", locale),
      ]);
      setIsDemo(session.user.roles.includes("teacher"));
      setItems(data.items);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : common("errorFallback"));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void load(); }, [locale]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const data = await apiRequest<Diagnosis>("/diagnoses", locale, {
        method: "POST",
        body: { fault_description: fault, printer_model_code: printerModelCode },
      });
      setLatest(data);
      setFault("");
      await load();
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : common("errorFallback"));
    } finally {
      setBusy(false);
    }
  }

  async function clearHistory() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await apiRequest<{ deleted_count: number }>("/diagnoses", locale, { method: "DELETE" });
      setItems([]);
      setLatest(null);
      setNotice(t("historyCleared"));
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : common("errorFallback"));
    } finally {
      setBusy(false);
    }
  }

  function renderAnswer(answer: string) {
    const blocks = answer.split(/\n{2,}/).map((b) => b.trim()).filter(Boolean);
    return <div className="diagnosis-answer">
      {blocks.map((block, idx) => {
        const lines = block.split("\n").map((l) => l.trim()).filter(Boolean);
        const hasBullets = lines.some((l) => l.startsWith("• "));
        if (hasBullets) {
          const heading = lines[0].startsWith("• ") ? null : lines[0];
          const bullets = lines.filter((l) => l.startsWith("• ")).map((l) => l.slice(2).trim());
          return <section className="diagnosis-section" key={idx}>
            {heading && <h4>{heading}</h4>}
            <ul>{bullets.map((b, bi) => <li key={bi}>{b}</li>)}</ul>
          </section>;
        }
        return <p key={idx}>{block}</p>;
      })}
    </div>;
  }

  function result(item: Diagnosis) {
    const label = item.status === "answered"
      ? (item.evidence.length && item.evidence.every(e => e.manifest_sha256)
        ? t("diagnosisResult") : t("syntheticResult"))
      : item.escalation_reason === "unsupported_printer_model"
        ? t("unsupportedModelResult")
        : t("humanReviewRequired");
    return <article className="panel" key={item.id}>
      <h3>{label}</h3>
      {item.status === "needs_human_review" && <p className="status-message info">{t("noReviewerQueue")}</p>}
      {renderAnswer(item.answer)}
      <p className="small">{item.fault_description}</p>
      {item.evidence.map((evidence) => {
        const tableMatch = evidence.source_locator?.match(/;table:(\d+);row:(\d+)/);
        return <section className="session-row" key={evidence.source_id}>
          <strong>{evidence.label === "Approved manufacturer knowledge" ? t("approvedKnowledge") : evidence.label}</strong>
          <p>{evidence.title} · {t("page")} {evidence.physical_page}
            {evidence.printed_page && <> · {t("printedPage")} {evidence.printed_page}</>}
            {tableMatch && <> · {t("tableLabel")} {tableMatch[1]} · {t("rowLabel")} {tableMatch[2]}</>}
          </p>
          {evidence.excerpt !== item.answer && (
            <details className="quote-toggle">
              <summary>{t("originalQuote")}</summary>
              <blockquote>{evidence.excerpt}</blockquote>
            </details>
          )}
          <small>{t("sourceId")}: {evidence.source_id}</small>
        </section>;
      })}
    </article>;
  }

  return <main className="page-wrap">
    <h1>{t("title")}</h1>
    {isDemo && <p className="status-message info">{t("demoInputNotice")}</p>}
    <section className="panel scenario-panel" aria-labelledby="scenario-heading">
      <h2 id="scenario-heading">{t("frequentProblems")}</h2>
      <p className="small">{t("scenarioNotice")}</p>
      <div className="scenario-grid">
        {scenarios.map(([label, description]) => <button
          className="secondary"
          type="button"
          key={label}
          onClick={() => setFault(t(description))}
        >{t(label)}</button>)}
      </div>
    </section>
    <form className="panel diagnosis-form" onSubmit={submit}>
      <div className="diagnosis-field">
        <label htmlFor="printer-model">{t("modelLabel")}</label>
        <select id="printer-model" value={printerModelCode} onChange={(event) => setPrinterModelCode(event.target.value)}>
          <option value="ender-3-v3-se">{t("modelName")}</option>
        </select>
        <p className="small">{t("modelScopeNotice")}</p>
      </div>
      <div className="diagnosis-field">
        <label htmlFor="fault">{t("fault")}</label>
        <textarea id="fault" value={fault} onChange={(event) => setFault(event.target.value)} maxLength={4000} required rows={7} />
      </div>
      <button disabled={busy || !fault.trim()}>{busy ? common("working") : t("submit")}</button>
    </form>
    {error && <p role="alert" className="status-message error">{error}</p>}
    {latest && <section><h2>{t("result")}</h2>{result(latest)}</section>}
    <section>
      <div className="inline">
        <h2>{t("history")}</h2>
        <button
          type="button"
          className="secondary"
          disabled={busy || (items.length === 0 && !latest)}
          onClick={clearHistory}
        >{t("clearHistory")}</button>
      </div>
      {notice && <p role="status" className="status-message success">{notice}</p>}
      {loading ? <p role="status">{common("loading")}</p> : items.length === 0 ? <p>{t("empty")}</p> : items.map(result)}
    </section>
  </main>;
}

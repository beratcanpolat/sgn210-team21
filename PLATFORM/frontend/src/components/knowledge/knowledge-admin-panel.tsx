"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import { useTranslations } from "next-intl";
import { ApiError, apiRequest, apiUpload } from "../../lib/api";

type Locale = "en" | "tr";
type DocumentRow = { id: string; title: string; manufacturer: string; model: string };
type Version = { release_manifest_sha256: string | null; id: string; source_sha256: string; byte_size: number; page_count: number; processing_status: string; publication_status: string; transcription_review_status: string; license_use_status: string; safety_approval_status: string; security_privacy_approval_status: string; publication_approval_status: string; source_pdf_available?: boolean };
type Page = { id: string; physical_page_number: number; printed_page_label: string | null; native_text: string | null; ocr_text: string | null; ocr_state: string; ocr_confidence: number | null; review_flags: string[]; review_status: string };
type ReviewItem = { id: string; item_type: string; content_sha256: string; review_status: string; document_page_id: string | null; document_table_id: string | null; document_table_row_id: string | null; document_chunk_id: string | null };
type TableRow = { id: string; row_number: number; cells: string[]; source_text: string; content_sha256: string; review_status: string; review_item_id: string | null };
type TableData = { id: string; page_id: string; table_number: number; title: string; headers: string[]; review_status: string; review_item_id: string | null; rows: TableRow[] };
type Chunk = { id: string; sequence_number: number; chunk_type: string; source_text: string; content_sha256: string; review_status: string; review_item_id: string | null; source_pages: Array<{ physical_page_number: number; printed_page_label: string | null; source_locator: string | null; native_text: string | null; ocr_text?: string | null }> };

export function KnowledgeAdminPanel({ locale }: { locale: Locale }) {
  const t = useTranslations("Knowledge");
  const [documents, setDocuments] = useState<DocumentRow[]>([]);
  const [selectedDocument, setSelectedDocument] = useState("");
  const [versions, setVersions] = useState<Version[]>([]);
  const [versionId, setVersionId] = useState("");
  const [pages, setPages] = useState<Page[]>([]);
  const [items, setItems] = useState<ReviewItem[]>([]);
  const [tables, setTables] = useState<TableData[]>([]);
  const [chunks, setChunks] = useState<Chunk[]>([]);
  const [rationale, setRationale] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const selectedVersion = useMemo(() => versions.find((version) => version.id === versionId), [versions, versionId]);

  async function loadDocuments() {
    const response = await apiRequest<DocumentRow[]>("/admin/knowledge-documents", locale);
    setDocuments(response);
    if (!selectedDocument && response[0]) setSelectedDocument(response[0].id);
  }

  async function loadDocument(documentId: string) {
    if (!documentId) return;
    const detail = await apiRequest<{ id: string; versions: Version[] }>(`/admin/knowledge-documents/${documentId}`, locale);
    setVersions(detail.versions);
    setVersionId((current) => detail.versions.some((version) => version.id === current) ? current : detail.versions[0]?.id ?? "");
  }

  async function loadVersion(id: string) {
    if (!id) return;
    const [pageData, reviewData, tableData, chunkData] = await Promise.all([
      apiRequest<Page[]>(`/admin/knowledge-versions/${id}/pages`, locale),
      apiRequest<ReviewItem[]>(`/admin/knowledge-versions/${id}/review-items`, locale),
      apiRequest<TableData[]>(`/admin/knowledge-versions/${id}/tables`, locale),
      apiRequest<Chunk[]>(`/admin/knowledge-versions/${id}/chunk-previews`, locale),
    ]);
    setPages(pageData); setItems(reviewData); setTables(tableData); setChunks(chunkData);
  }

  useEffect(() => { loadDocuments().catch((cause) => setError(cause instanceof Error ? cause.message : t("loadError"))); }, []);
  useEffect(() => { loadDocument(selectedDocument).catch((cause) => setError(cause instanceof Error ? cause.message : t("loadError"))); }, [selectedDocument]);
  useEffect(() => { loadVersion(versionId).catch((cause) => setError(cause instanceof Error ? cause.message : t("loadError"))); }, [versionId]);

  function statusLabel(status: string) {
    const labels: Record<string, string> = {
      pending_review: t("pendingReview"), approved: t("approved"), rejected: t("rejected"), stale: t("stale"),
      quarantined: t("quarantined"), extracted: t("extracted"), extracting: t("extracting"), failed: t("failed"),
      not_started: t("notStarted"), unknown: t("unknown"), approved_for_internal_use: t("approvedForInternalUse"),
      completed: t("completed"), not_required: t("notRequired"), needs_review: t("needsReview"),
    };
    return labels[status] ?? status;
  }

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setMessage("");
    const formElement = event.currentTarget;
    try {
      const form = new FormData(formElement);
      const result = await apiUpload<{ document_id: string }>("/admin/knowledge-documents/upload", locale, form);
      await loadDocuments(); setSelectedDocument(result.document_id); setMessage(t("uploadComplete")); formElement.reset();
    } catch (cause) { setError(cause instanceof Error ? cause.message : t("actionFailed")); }
    finally { setBusy(false); }
  }

  async function extract() {
    if (!versionId) return;
    setBusy(true); setError(""); setMessage("");
    try { await apiRequest(`/admin/knowledge-versions/${versionId}/extraction-jobs`, locale, { method: "POST", body: {} }); await loadDocument(selectedDocument); await loadVersion(versionId); setMessage(t("extractionComplete")); }
    catch (cause) { setError(cause instanceof Error ? cause.message : t("actionFailed")); }
    finally { setBusy(false); }
  }

  async function decide(item: ReviewItem | { id: string; content_sha256: string }, decision: "approved" | "rejected") {
    if (!rationale.trim() || rationale.trim().length < 8) { setError(t("rationaleRequired")); return; }
    setBusy(true); setError("");
    try {
      await apiRequest(`/admin/knowledge-review-items/${item.id}/decisions`, locale, { method: "POST", body: { decision, content_sha256: item.content_sha256, rationale, checklist_version: "phase2-review-v1" } });
      await loadDocument(selectedDocument); await loadVersion(versionId); setMessage(t("decisionSaved"));
    } catch (cause) { setError(cause instanceof Error ? cause.message : t("actionFailed")); }
    finally { setBusy(false); }
  }

  async function approve(type: "license_use" | "safety" | "security_privacy" | "publication") {
    if (!selectedVersion || !rationale.trim() || rationale.trim().length < 8) { setError(t("rationaleRequired")); return; }
    setBusy(true); setError("");
    try {
      const subject = type === "publication" ? selectedVersion.release_manifest_sha256 : selectedVersion.source_sha256;
      if (!subject) { setError(t("actionFailed")); return; }
      await apiRequest(`/admin/knowledge-versions/${versionId}/approvals/${type}`, locale, { method: "POST", body: { decision: "approved", subject_sha256: subject, rationale, policy_version: "phase2-review-v1" } });
      await loadDocument(selectedDocument); setMessage(t("decisionSaved"));
    } catch (cause) { setError(cause instanceof Error ? cause.message : t("actionFailed")); }
    finally { setBusy(false); }
  }

  async function publish() {
    if (!selectedVersion?.release_manifest_sha256 || selectedVersion.publication_approval_status !== "approved") return;
    setBusy(true); setError(""); setMessage("");
    try {
      await apiRequest(`/admin/knowledge-versions/${versionId}/publish`, locale, { method: "POST", body: {} });
      await loadDocument(selectedDocument);
      setMessage(t("versionPublished"));
    } catch (cause) { setError(cause instanceof Error ? cause.message : t("actionFailed")); }
    finally { setBusy(false); }
  }

  async function createChunks() {
    if (!versionId) return;
    setBusy(true); setError("");
    try { await apiRequest(`/admin/knowledge-versions/${versionId}/chunk-previews`, locale, { method: "POST", body: {} }); await loadVersion(versionId); setMessage(t("chunkPreviewCreated")); }
    catch (cause) { setError(cause instanceof Error ? cause.message : t("actionFailed")); }
    finally { setBusy(false); }
  }

  const itemFor = (id: string | null) => id ? items.find((item) => item.id === id) : undefined;

  const summary = useMemo(() => {
    const sparsePages = pages.filter((p) => (p.native_text ?? "").trim().length < 30).length;
    const flaggedPages = pages.filter((p) => p.review_flags.length > 0).map((p) => p.physical_page_number);
    const pendingPages = items.filter((i) => i.document_page_id && i.review_status !== "approved").length;
    const pendingTables = items.filter((i) => (i.document_table_id || i.document_table_row_id) && i.review_status !== "approved").length;
    const pendingChunks = items.filter((i) => i.document_chunk_id && i.review_status !== "approved").length;
    let nextStepKey = "nextStepDone";
    if (!selectedVersion || selectedVersion.processing_status !== "extracted") nextStepKey = "nextStepExtract";
    else if (selectedVersion.publication_status === "published") nextStepKey = "nextStepDone";
    else if (rationale.trim().length < 8) nextStepKey = "nextStepRationale";
    else if (pendingPages > 0 || pendingTables > 0) nextStepKey = "nextStepReviewPages";
    else if (chunks.length === 0) nextStepKey = "nextStepCreateChunks";
    else if (pendingChunks > 0) nextStepKey = "nextStepReviewChunks";
    else if (
      selectedVersion.license_use_status !== "approved_for_internal_use" ||
      selectedVersion.safety_approval_status !== "approved" ||
      selectedVersion.security_privacy_approval_status !== "approved" ||
      selectedVersion.publication_approval_status !== "approved"
    ) nextStepKey = "nextStepVersionGates";
    else nextStepKey = "nextStepPublish";
    return { sparsePages, flaggedPages, pendingPages, pendingTables, pendingChunks, nextStepKey };
  }, [pages, items, chunks, selectedVersion, rationale]);

  return <main className="page-shell">
    <section className="form-card" aria-labelledby="knowledge-title">
      <h1 id="knowledge-title">{t("title")}</h1>
      <p>{t("intro")}</p>
      {error && <p role="alert">{error}</p>}{message && <p role="status">{message}</p>}
      <form onSubmit={upload} className="form-stack" encType="multipart/form-data">
        <h2>{t("uploadTitle")}</h2>
        <label>{t("documentTitle")}<input name="title" required maxLength={240} /></label>
        <label>{t("manufacturer")}<input name="manufacturer" defaultValue="Creality" required maxLength={160} /></label>
        <label>{t("documentLanguage")}<select name="document_language" defaultValue="en"><option value="en">English</option><option value="tr">Türkçe</option></select></label>
        <label>{t("pdfFile")}<input name="file" type="file" accept="application/pdf,.pdf" required /></label>
        <button type="submit" disabled={busy}>{busy ? t("working") : t("uploadButton")}</button>
      </form>
    </section>

    <section className="form-card">
      <h2>{t("documents")}</h2>
      <label>{t("selectDocument")}<select value={selectedDocument} onChange={(event) => setSelectedDocument(event.target.value)}><option value="">—</option>{documents.map((document) => <option key={document.id} value={document.id}>{document.title}</option>)}</select></label>
      <label>{t("selectVersion")}<select value={versionId} onChange={(event) => setVersionId(event.target.value)}><option value="">—</option>{versions.map((version) => <option key={version.id} value={version.id}>{version.source_sha256.slice(0, 12)} · {statusLabel(version.publication_status)}</option>)}</select></label>
      {selectedVersion && <>
        <p>{t("sourceHash")}: <code>{selectedVersion.source_sha256}</code></p>
        <p>{t("processingStatus")}: {statusLabel(selectedVersion.processing_status)} · {t("publicationStatus")}: {statusLabel(selectedVersion.publication_status)}</p>
        <p>{t("approvalGates")}: {t("transcription")}: {statusLabel(selectedVersion.transcription_review_status)} · {t("licenseUse")}: {statusLabel(selectedVersion.license_use_status)} · {t("safety")}: {statusLabel(selectedVersion.safety_approval_status)} · {t("securityPrivacy")}: {statusLabel(selectedVersion.security_privacy_approval_status)}</p>
        <button type="button" disabled={busy || selectedVersion.processing_status === "extracted"} onClick={extract}>{t("runExtraction")}</button>
        {selectedVersion.source_pdf_available !== false && <a className="button-link" href={`/api/v1/admin/knowledge-versions/${versionId}/source.pdf`} target="_blank" rel="noreferrer">{t("openSourcePdf")}</a>}
        <h3>{t("approvalDecisions")}</h3>
        {selectedVersion.release_manifest_sha256 && <p>{t("manifestHash")}: <code>{selectedVersion.release_manifest_sha256}</code></p>}
        <div className="button-row"><button type="button" disabled={busy} onClick={() => approve("license_use")}>{t("approveLicense")}</button><button type="button" disabled={busy} onClick={() => approve("safety")}>{t("approveSafety")}</button><button type="button" disabled={busy} onClick={() => approve("security_privacy")}>{t("approveSecurity")}</button><button type="button" disabled={busy || !selectedVersion.release_manifest_sha256 || selectedVersion.publication_status !== "quarantined"} onClick={() => approve("publication")}>{t("approvePublication")}</button></div>
        {selectedVersion.publication_status === "quarantined" && selectedVersion.publication_approval_status === "approved" &&
          <button type="button" disabled={busy || !selectedVersion.release_manifest_sha256} onClick={publish}>{t("publishVersion")}</button>}
      </>}
    </section>

    {selectedVersion && <section className="form-card">
      <h2>{t("reviewWorkspace")}</h2>
      <div className="panel" aria-live="polite">
        <h3>{t("qualitySummaryTitle")}</h3>
        <p>{t("qualityStats", { pages: pages.length, sparse: summary.sparsePages, flagged: summary.flaggedPages.length, tables: tables.length, chunks: chunks.length })}</p>
        {summary.flaggedPages.length > 0 && <p>{t("flaggedPageNumbers")} {summary.flaggedPages.join(", ")}</p>}
        <p>{t("pendingSummary", { pages: summary.pendingPages, tables: summary.pendingTables, chunks: summary.pendingChunks })}</p>
        <p className="status-message info"><strong>{t(summary.nextStepKey)}</strong></p>
      </div>
      <label>{t("rationale")}<textarea value={rationale} onChange={(event) => setRationale(event.target.value)} minLength={8} maxLength={2000} rows={3} /></label>
      {pages.map((page) => <article key={page.id} className="review-page">
        <h3>{t("physicalPage")} {page.physical_page_number}{page.printed_page_label ? ` · ${t("printedPage")} ${page.printed_page_label}` : ""} · {statusLabel(page.review_status)}</h3>
        {page.review_flags.length > 0 && <p>{t("reviewFlags")}: {page.review_flags.join(", ")}</p>}
        {page.ocr_confidence !== null && <p>{t("ocrConfidence")}: {page.ocr_confidence.toFixed(1)}%</p>}
        <div className="review-columns"><div><h4>{t("nativeText")}</h4><pre>{page.native_text || t("noText")}</pre></div><div><h4>{t("ocrText")} · {statusLabel(page.ocr_state)}</h4><pre>{page.ocr_text || t("noOcrText")}</pre></div></div>
        {items.filter((item) => item.document_page_id === page.id).map((item) => <div key={item.id} className="button-row"><span>{item.item_type === "ocr_transcription" ? t("ocrText") : t("nativeText")} · {statusLabel(item.review_status)}</span><button type="button" disabled={busy || item.review_status !== "pending_review"} onClick={() => decide(item, "approved")}>{item.item_type === "ocr_transcription" ? t("approveOcr") : t("approveTranscription")}</button><button type="button" disabled={busy || item.review_status !== "pending_review"} onClick={() => decide(item, "rejected")}>{t("reject")}</button></div>)}
        {selectedVersion.source_pdf_available === false
          ? <p className="status-message info">{t("sourcePdfUnavailable")}</p>
          : <iframe title={`${t("sourcePdfPage")} ${page.physical_page_number}`} src={`/api/v1/admin/knowledge-versions/${versionId}/source.pdf#page=${page.physical_page_number}`} className="pdf-frame" />}
      </article>)}
      {tables.map((table) => { const tableItem = itemFor(table.review_item_id); return <article key={table.id} className="review-page"><h3>{t("table")} {table.table_number} · {t("physicalPage")} {pages.find((page) => page.id === table.page_id)?.physical_page_number}</h3><p>{t("extractedTitle")} {table.title} · {statusLabel(table.review_status)}</p>{tableItem && <div className="button-row"><button type="button" disabled={busy || tableItem.review_status !== "pending_review"} onClick={() => decide(tableItem, "approved")}>{t("approveTable")}</button><button type="button" disabled={busy || tableItem.review_status !== "pending_review"} onClick={() => decide(tableItem, "rejected")}>{t("reject")}</button></div>}<table><thead><tr>{table.headers.map((header, index) => <th key={index}>{header || t("emptyHeader")}</th>)}</tr></thead><tbody>{table.rows.map((row) => { const item = itemFor(row.review_item_id); return <tr key={row.id}><td colSpan={Math.max(table.headers.length, 1)}><strong>{t("row")} {row.row_number}</strong><pre>{row.source_text}</pre><span>{statusLabel(row.review_status)}</span>{item && <div className="button-row"><button type="button" disabled={busy || item.review_status !== "pending_review"} onClick={() => decide(item, "approved")}>{t("approveRow")}</button><button type="button" disabled={busy || item.review_status !== "pending_review"} onClick={() => decide(item, "rejected")}>{t("reject")}</button></div>}</td></tr>; })}</tbody></table></article>; })}
      <div className="button-row"><button type="button" disabled={busy} onClick={createChunks}>{t("createChunkPreview")}</button></div>
      {chunks.map((chunk) => { const item = itemFor(chunk.review_item_id); return <article key={chunk.id} className="review-page"><h3>{t("chunk")} {chunk.sequence_number} · {statusLabel(chunk.review_status)} · {chunk.source_pages.map((page) => `${t("physicalPage")} ${page.physical_page_number}`).join(", ")}</h3><div className="review-columns"><div><h4>{t("originalPageText")}</h4><pre>{chunk.source_pages.map((page) => page.ocr_text ?? page.native_text ?? "").join("\n")}</pre></div><div><h4>{t("chunkText")}</h4><pre>{chunk.source_text}</pre></div></div>{item && <div className="button-row"><button type="button" disabled={busy} onClick={() => decide(item, "approved")}>{t("approveChunk")}</button><button type="button" disabled={busy} onClick={() => decide(item, "rejected")}>{t("reject")}</button></div>}</article>; })}
    </section>}
  </main>;
}

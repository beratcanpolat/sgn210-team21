import { KnowledgeAdminPanel } from "../../../../components/knowledge/knowledge-admin-panel";

export default async function KnowledgeAdminPage({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  return <KnowledgeAdminPanel locale={locale === "tr" ? "tr" : "en"} />;
}

import {getTranslations} from "next-intl/server";
import {Link} from "../../i18n/navigation";
export default async function Home({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "Home" });

  return (
    <main className="page-wrap">
      <p className="muted">{t("appName")}</p>
      <h1>{t("title")}</h1>
      <p>{t("description")}</p>
      <p>{t("stage")}</p>
      <div className="form-actions"><Link className="button" href="/register">{t("register")}</Link><Link className="button secondary" href="/login">{t("login")}</Link></div>
    </main>
  );
}

import { getTranslations } from "next-intl/server";
import { Link } from "../i18n/navigation";
import { AuthNavigation } from "./auth/auth-navigation";
import { LocaleSwitcher } from "./locale-switcher";

export async function SiteHeader() {
  const nav = await getTranslations("Nav");
  const common = await getTranslations("Common");
  return (
    <header className="site-header">
      <Link className="brand" href="/">{nav("product")}</Link>
      <nav className="site-nav" aria-label={common("home")}>
        <Link href="/audit">{nav("audit")}</Link>
        <AuthNavigation />
        <LocaleSwitcher />
      </nav>
    </header>
  );
}

import { ProfilePanel } from "../../../components/profile/profile-panel";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";

export default async function ProfilePage({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  const sessionToken = (await cookies()).get("platform_session")?.value;
  if (!sessionToken) redirect(`/${locale}/login`);

  const apiOrigin = process.env.USER_API_INTERNAL_URL ?? "http://localhost:8000";
  const response = await fetch(`${apiOrigin}/api/v1/auth/session`, {
    headers: { Cookie: `platform_session=${sessionToken}` },
    cache: "no-store",
  });
  if (response.status === 401 || response.status === 403) redirect(`/${locale}/login`);
  if (!response.ok) throw new Error("Unable to validate the current session.");

  return <ProfilePanel />;
}

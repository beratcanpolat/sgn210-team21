import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { DiagnosisPanel } from "../../../components/diagnosis/diagnosis-panel";

export default async function DiagnosisPage({params}:{params:Promise<{locale:string}>}){
 const {locale}=await params;const token=(await cookies()).get("platform_session")?.value;if(!token)redirect(`/${locale}/login`);
 const origin=process.env.USER_API_INTERNAL_URL??"http://localhost:8000";const response=await fetch(`${origin}/api/v1/auth/session`,{headers:{Cookie:`platform_session=${token}`},cache:"no-store"});if(response.status===401||response.status===403)redirect(`/${locale}/login`);if(!response.ok)throw new Error("Unable to validate the current session.");
 return <DiagnosisPanel/>;
}

import type { Metadata } from "next";
import { AuthForm } from "@/components/trace/AuthForm";
export const metadata: Metadata = { title: "Create an account", robots: { index: false, follow: false } };
export default function SignupPage() { return <AuthForm mode="signup" />; }

"use client";

import Link from "next/link";
import { useState } from "react";
import { AlertCircle, CheckCircle2, LoaderCircle, LockKeyhole } from "lucide-react";
import { useAuth } from "@/components/trace/AuthProvider";

type AuthMode = "signup" | "login" | "recover" | "reset";
const copy: Record<AuthMode, { title: string; lede: string; button: string }> = {
  signup: { title: "Create your TRACE account", lede: "Save private investigations and control how you share reports.", button: "Create account" },
  login: { title: "Welcome back", lede: "Sign in to continue to your private TRACE workspace.", button: "Sign in" },
  recover: { title: "Reset your password", lede: "Enter your account email. If email recovery is enabled, Supabase will send a secure reset link.", button: "Send reset link" },
  reset: { title: "Choose a new password", lede: "Set a new password for the signed-in recovery session.", button: "Update password" },
};

export function AuthForm({ mode }: { mode: AuthMode }) {
  const { supabase, configured, user, loading } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setMessage("");
    if (!supabase || !configured) {
      setError("Authentication is not configured. Connect a dedicated TRACE Supabase project and apply the documented schema before using accounts.");
      return;
    }
    if (mode !== "reset" && !email.trim()) {
      setError("Enter your email address.");
      return;
    }
    if ((mode === "signup" || mode === "login" || mode === "reset") && password.length < 10) {
      setError("Use a password with at least 10 characters.");
      return;
    }
    if ((mode === "signup" || mode === "reset") && password !== confirmPassword) {
      setError("The passwords do not match.");
      return;
    }
    setBusy(true);
    try {
      if (mode === "signup") {
        const { data, error: authError } = await supabase.auth.signUp({
          email: email.trim(),
          password,
          options: { emailRedirectTo: `${window.location.origin}/dashboard` },
        });
        if (authError) throw authError;
        setMessage(data.session ? "Your account is ready. You are signed in." : "Signup submitted. If email confirmation is enabled, check your inbox to complete registration.");
      } else if (mode === "login") {
        const { error: authError } = await supabase.auth.signInWithPassword({ email: email.trim(), password });
        if (authError) throw authError;
        window.location.assign("/dashboard");
      } else if (mode === "recover") {
        const { error: authError } = await supabase.auth.resetPasswordForEmail(email.trim(), {
          redirectTo: `${window.location.origin}/reset-password`,
        });
        if (authError) throw authError;
        setMessage("If the account exists and email delivery is configured, a password-reset link has been sent.");
      } else {
        const { error: authError } = await supabase.auth.updateUser({ password });
        if (authError) throw authError;
        setMessage("Your password was updated. You can continue to your workspace.");
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The authentication request could not be completed.");
    } finally {
      setBusy(false);
    }
  }

  const modeCopy = copy[mode];
  return (
    <div className="auth-page">
      <div className="auth-main">
        <p className="page-kicker">Private workspace</p>
        <h1>{modeCopy.title}</h1>
        <p>{modeCopy.lede}</p>
        {mode === "reset" && loading && <div className="setup-notice">Checking your password-reset session…</div>}
        {mode === "reset" && !loading && !user && <div className="setup-notice"><strong>Recovery session not found.</strong>Open the password-reset link from your email in this browser, or request a new one.</div>}
        {!configured && <div className="setup-notice"><strong>Account services are not connected yet.</strong>TRACE intentionally does not reuse credentials from other connected products. The local investigation workflow remains available; see <Link href="/how-it-works">how TRACE works</Link> and the setup documentation in the repository.</div>}
        {error && <div className="alert-box error" role="alert"><AlertCircle size={15} />{error}</div>}
        {message && <div className="alert-box success" role="status"><CheckCircle2 size={15} />{message}</div>}
        <form className="auth-card" onSubmit={submit}>
          {mode !== "reset" && <div className="form-field"><label htmlFor="auth-email">Email address</label><input id="auth-email" type="email" autoComplete="email" required maxLength={254} value={email} onChange={(event) => setEmail(event.target.value)} placeholder="name@example.com" /></div>}
          {(mode === "signup" || mode === "login" || mode === "reset") && <div className="form-field"><label htmlFor="auth-password">{mode === "reset" ? "New password" : "Password"}</label><input id="auth-password" type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} minLength={10} required value={password} onChange={(event) => setPassword(event.target.value)} placeholder="At least 10 characters" /></div>}
          {(mode === "signup" || mode === "reset") && <div className="form-field"><label htmlFor="auth-confirm">Confirm password</label><input id="auth-confirm" type="password" autoComplete="new-password" minLength={10} required value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} placeholder="Enter it again" /></div>}
          <button className="button button-dark" type="submit" disabled={busy || !configured || (mode === "reset" && !user)}>{busy ? <LoaderCircle className="spin" size={15} /> : <LockKeyhole size={15} />}{modeCopy.button}</button>
          {mode === "login" && <p className="auth-alt"><Link href="/recover">Forgot password?</Link></p>}
          {mode === "signup" && <p className="auth-alt">Already have an account? <Link href="/login">Sign in</Link></p>}
          {mode === "login" && <p className="auth-alt">New to TRACE? <Link href="/signup">Create an account</Link></p>}
          {mode === "recover" && <p className="auth-alt"><Link href="/login">Return to sign in</Link></p>}
          {mode === "reset" && <p className="auth-alt"><Link href="/recover">Request another reset link</Link></p>}
        </form>
      </div>
      <aside className="auth-aside">
        <h2>Private by default.</h2>
        <p>Your account is for managing investigations—not for turning popularity into truth.</p>
        <ul>
          <li>New reports start private.</li>
          <li>Unlisted and public sharing require an explicit choice.</li>
          <li>Saved investigations are available only to their owner under database Row Level Security.</li>
          <li>No account is required for a local draft in this development build.</li>
        </ul>
        <p>TRACE does not currently claim to be a production-ready identity provider. Review the service setup status before relying on account features.</p>
      </aside>
    </div>
  );
}

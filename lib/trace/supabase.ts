import { createClient, type SupabaseClient } from "@supabase/supabase-js";

let browserClient: SupabaseClient | null = null;

function configuredBaseUrl(): string | null {
  const raw = process.env.NEXT_PUBLIC_TRACE_SUPABASE_URL?.trim();
  if (!raw) return null;
  try {
    const url = new URL(raw);
    const localDevelopmentHost = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname.toLowerCase());
    if (url.username || url.password || url.search || url.hash) return null;
    if (url.protocol !== "https:" && !(localDevelopmentHost && url.protocol === "http:")) return null;
    if (!url.hostname || url.hostname.includes(" ")) return null;
    return url.toString().replace(/\/$/, "");
  } catch {
    return null;
  }
}

function publishableKey(): string | null {
  const key = process.env.NEXT_PUBLIC_TRACE_SUPABASE_PUBLISHABLE_KEY?.trim();
  return key || null;
}

export function isTraceSupabaseConfigured(): boolean {
  return Boolean(configuredBaseUrl() && publishableKey());
}

export function getTraceSupabase(): SupabaseClient | null {
  const url = configuredBaseUrl();
  const key = publishableKey();
  if (!url || !key) return null;
  if (!browserClient) {
    browserClient = createClient(url, key, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: true,
      },
      realtime: { params: { eventsPerSecond: 4 } },
    });
  }
  return browserClient;
}

export function getPublicSupabaseClient(): SupabaseClient | null {
  const url = configuredBaseUrl();
  const key = publishableKey();
  if (!url || !key) return null;
  return createClient(url, key, { auth: { persistSession: false, autoRefreshToken: false } });
}

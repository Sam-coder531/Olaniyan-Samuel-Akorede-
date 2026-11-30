import { createClient } from "@supabase/supabase-js";
import { isTraceSupabaseConfigured } from "@/lib/trace/supabase";
import { parsePublicReportSnapshot } from "@/lib/trace/report";
import type { PublicReportSnapshot } from "@/lib/trace/types";

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export interface SharedReportRecord {
  report_id: string;
  investigation_id: string;
  version: number;
  visibility: "public" | "unlisted";
  share_token: string;
  published_at: string;
  correction_note: string;
  content: PublicReportSnapshot;
  history: Array<{ version: number; published_at: string; change_note: string }>;
}

export type SharedReportResult =
  | { status: "found"; report: SharedReportRecord }
  | { status: "unconfigured" | "not_found" | "error" };

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function parseSharedReport(value: unknown, requestedToken: string): SharedReportRecord | null {
  if (!isRecord(value)) return null;
  if (typeof value.report_id !== "string" || !UUID_PATTERN.test(value.report_id)) return null;
  if (typeof value.investigation_id !== "string" || !UUID_PATTERN.test(value.investigation_id)) return null;
  if (!Number.isSafeInteger(value.version) || (value.version as number) < 1) return null;
  if (value.visibility !== "public" && value.visibility !== "unlisted") return null;
  if (typeof value.share_token !== "string" || !UUID_PATTERN.test(value.share_token) || value.share_token.toLowerCase() !== requestedToken.toLowerCase()) return null;
  if (typeof value.published_at !== "string" || value.published_at.length > 80) return null;
  if (typeof value.correction_note !== "string" || value.correction_note.length > 1_000) return null;
  const content = parsePublicReportSnapshot(value.content);
  if (!content) return null;
  if (!Array.isArray(value.history) || value.history.length > 50) return null;
  const history: SharedReportRecord["history"] = [];
  for (const item of value.history) {
    if (!isRecord(item) || !Number.isSafeInteger(item.version) || (item.version as number) < 1 ||
        typeof item.published_at !== "string" || item.published_at.length > 80 ||
        typeof item.change_note !== "string" || item.change_note.length > 1_000) return null;
    history.push({ version: item.version as number, published_at: item.published_at, change_note: item.change_note });
  }
  return {
    report_id: value.report_id,
    investigation_id: value.investigation_id,
    version: value.version as number,
    visibility: value.visibility,
    share_token: value.share_token,
    published_at: value.published_at,
    correction_note: value.correction_note,
    content,
    history,
  };
}

export async function getSharedReport(token: string): Promise<SharedReportResult> {
  if (!isTraceSupabaseConfigured()) return { status: "unconfigured" };
  if (!UUID_PATTERN.test(token)) return { status: "not_found" };

  try {
    const supabase = createClient(
      process.env.NEXT_PUBLIC_TRACE_SUPABASE_URL!,
      process.env.NEXT_PUBLIC_TRACE_SUPABASE_PUBLISHABLE_KEY!,
      { auth: { persistSession: false, autoRefreshToken: false } },
    );
    const { data, error } = await supabase.rpc("get_shared_report", { p_share_token: token });
    if (error) return { status: "error" };
    if (!data) return { status: "not_found" };
    const report = parseSharedReport(data, token);
    return report ? { status: "found", report } : { status: "error" };
  } catch {
    return { status: "error" };
  }
}

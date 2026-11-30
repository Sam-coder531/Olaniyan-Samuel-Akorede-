import { NextResponse } from "next/server";
import { isTraceSupabaseConfigured } from "@/lib/trace/supabase";

export const dynamic = "force-dynamic";

export async function GET() {
  const aiConfigured = Boolean(
    process.env.TRACE_AI_BASE_URL &&
      process.env.TRACE_AI_API_KEY &&
      process.env.TRACE_AI_MODEL,
  );
  const factCheckConfigured = Boolean(process.env.FACT_CHECK_API_KEY);
  return NextResponse.json(
    {
      product: "TRACE",
      status: "available",
      integrations: {
        supabase: isTraceSupabaseConfigured() ? "configured" : "not_configured",
        aiClaimSuggestions: aiConfigured ? "configured" : "not_configured",
        publishedFactChecks: factCheckConfigured ? "configured" : "not_configured",
        c2paProvenance: "not_configured",
        fileScanning: "not_configured",
        cloudFileStorage: "not_configured",
      },
      notes: [
        "A configured integration does not mean it has been end-to-end verified.",
        "TRACE does not fetch user-submitted URLs or upload files in this build.",
      ],
    },
    { headers: { "Cache-Control": "no-store, max-age=0" } },
  );
}

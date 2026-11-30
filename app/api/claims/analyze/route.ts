import { NextResponse } from "next/server";
import { checkRateLimit } from "@/lib/server/rate-limit";
import { readBoundedJsonObject } from "@/lib/server/request-json";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

function getConfiguredEndpoint(): string | null {
  const raw = process.env.TRACE_AI_BASE_URL;
  if (!raw) return null;
  try {
    const endpoint = new URL(raw);
    if (
      endpoint.protocol !== "https:" ||
      endpoint.username ||
      endpoint.password ||
      endpoint.hostname === "localhost" ||
      endpoint.hostname.endsWith(".local") ||
      endpoint.hostname.endsWith(".internal") ||
      /^\d{1,3}(?:\.\d{1,3}){3}$/.test(endpoint.hostname) ||
      endpoint.hostname.includes(":")
    ) return null;
    return `${endpoint.toString().replace(/\/$/, "")}/chat/completions`;
  } catch {
    return null;
  }
}

export async function POST(request: Request) {
  if (!checkRateLimit(request, "claims", 6, 60_000)) {
    return NextResponse.json({ error: "Too many claim-analysis requests. Try again shortly." }, { status: 429 });
  }

  const parsedBody = await readBoundedJsonObject(request, 32 * 1024);
  if (!parsedBody.ok) {
    return NextResponse.json({ error: parsedBody.message }, { status: parsedBody.status });
  }
  const body = parsedBody.value;
  const text = typeof body.text === "string" ? body.text.trim() : "";
  if (!text || text.length > 6_000) {
    return NextResponse.json({ error: "Provide between 1 and 6,000 characters of text." }, { status: 400 });
  }
  if (body.consent !== true) {
    return NextResponse.json({ error: "Explicit consent to send this text to the configured AI provider is required." }, { status: 400 });
  }

  const endpoint = getConfiguredEndpoint();
  const apiKey = process.env.TRACE_AI_API_KEY;
  const model = process.env.TRACE_AI_MODEL;
  if (!endpoint || !apiKey || !model) {
    return NextResponse.json({ error: "AI claim suggestions are not configured. You can still add and edit claims manually." }, { status: 503 });
  }

  try {
    const response = await fetch(endpoint, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${apiKey}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        model,
        temperature: 0.1,
        response_format: { type: "json_object" },
        messages: [
          {
            role: "system",
            content: "Identify only independently checkable factual claims explicitly present in the supplied text. Return a JSON object with claims (array of concise strings, maximum 8) and ambiguity_notes (array of short strings). Do not decide whether claims are true, do not add sources, do not invent facts, and do not return private reasoning. Preserve qualifications and attribution from the text.",
          },
          { role: "user", content: text },
        ],
      }),
      cache: "no-store",
      signal: AbortSignal.timeout(12_000),
    });
    if (!response.ok) {
      return NextResponse.json({ error: "The configured AI provider did not complete the request. No claim result was saved." }, { status: 502 });
    }

    const providerBody: unknown = await response.json();
    const content = (providerBody as { choices?: Array<{ message?: { content?: unknown } }> })
      .choices?.[0]?.message?.content;
    if (typeof content !== "string") {
      return NextResponse.json({ error: "The configured AI provider returned an unsupported response." }, { status: 502 });
    }
    const parsed: unknown = JSON.parse(content);
    const record = parsed as { claims?: unknown; ambiguity_notes?: unknown };
    const claims = Array.isArray(record.claims)
      ? record.claims.filter((claim): claim is string => typeof claim === "string" && claim.trim().length > 0).map((claim) => claim.trim()).slice(0, 8)
      : [];
    const ambiguityNotes = Array.isArray(record.ambiguity_notes)
      ? record.ambiguity_notes.filter((note): note is string => typeof note === "string" && note.trim().length > 0).map((note) => note.trim()).slice(0, 8)
      : [];
    if (!claims.length) {
      return NextResponse.json({ error: "The configured AI provider returned no usable claim suggestions." }, { status: 502 });
    }
    return NextResponse.json({ claims, ambiguityNotes, method: "AI suggestions; user review required" }, { headers: { "Cache-Control": "no-store" } });
  } catch {
    return NextResponse.json({ error: "The claim-suggestion service is temporarily unavailable. No analysis was saved." }, { status: 502 });
  }
}

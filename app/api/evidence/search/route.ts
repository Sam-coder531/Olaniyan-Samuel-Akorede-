import { NextResponse } from "next/server";
import { checkRateLimit } from "@/lib/server/rate-limit";
import { readBoundedJsonObject } from "@/lib/server/request-json";
import type { FactCheckResult } from "@/lib/trace/types";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

interface GoogleReview {
  publisher?: { name?: string; site?: string };
  url?: string;
  title?: string;
  reviewDate?: string;
  textualRating?: string;
}
interface GoogleClaim {
  text?: string;
  claimant?: string;
  claimDate?: string;
  claimReview?: GoogleReview[];
}

function httpsUrl(value: string | undefined): string | null {
  if (!value || value.length > 2_048) return null;
  try {
    const url = new URL(value);
    if (url.protocol !== "https:" || url.username || url.password) return null;
    return url.toString();
  } catch {
    return null;
  }
}

export async function POST(request: Request) {
  if (!checkRateLimit(request, "fact-checks", 8, 60_000)) {
    return NextResponse.json({ error: "Too many evidence searches. Try again shortly." }, { status: 429 });
  }

  const parsedBody = await readBoundedJsonObject(request, 8 * 1024);
  if (!parsedBody.ok) {
    return NextResponse.json({ error: parsedBody.message }, { status: parsedBody.status });
  }
  const body = parsedBody.value;
  const claim = typeof body.claim === "string" ? body.claim.trim() : "";
  if (claim.length < 8 || claim.length > 1_000) {
    return NextResponse.json({ error: "Provide a claim between 8 and 1,000 characters." }, { status: 400 });
  }
  if (body.consent !== true) {
    return NextResponse.json({ error: "Explicit consent to send this claim to the configured fact-check search service is required." }, { status: 400 });
  }
  const apiKey = process.env.FACT_CHECK_API_KEY;
  if (!apiKey) {
    return NextResponse.json({ error: "Published fact-check retrieval is not configured. Add a source manually or continue without it." }, { status: 503 });
  }

  const url = new URL("https://factchecktools.googleapis.com/v1alpha1/claims:search");
  url.searchParams.set("query", claim);
  url.searchParams.set("pageSize", "10");
  url.searchParams.set("key", apiKey);

  try {
    const response = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(9_000) });
    if (!response.ok) {
      return NextResponse.json({ error: "The published fact-check search service did not complete this search." }, { status: 502 });
    }
    const payload = await response.json() as { claims?: GoogleClaim[] };
    const retrievedAt = new Date().toISOString();
    const results: FactCheckResult[] = [];
    for (const item of payload.claims ?? []) {
      for (const review of item.claimReview ?? []) {
        const safeUrl = httpsUrl(review.url);
        if (!safeUrl) continue;
        results.push({
          claimText: item.text?.slice(0, 1_000) ?? "",
          claimant: item.claimant?.slice(0, 240) ?? null,
          claimDate: item.claimDate?.slice(0, 80) ?? null,
          title: review.title?.trim().slice(0, 400) || "Published fact-check",
          publisher: review.publisher?.name?.slice(0, 200) ?? "Publisher not supplied",
          publisherSite: review.publisher?.site?.slice(0, 200) ?? null,
          url: safeUrl,
          reviewDate: review.reviewDate?.slice(0, 80) ?? null,
          rating: review.textualRating?.slice(0, 200) ?? null,
          retrievedAt,
          origin: "google_factcheck_api",
          reviewStatus: "unverified",
        });
      }
    }
    return NextResponse.json(
      { results: results.slice(0, 20), retrievedAt, source: "Google Fact Check Tools API", note: "Search results are references to published fact-checks; TRACE does not independently verify their conclusions." },
      { headers: { "Cache-Control": "no-store" } },
    );
  } catch {
    return NextResponse.json({ error: "The published fact-check search service is temporarily unavailable." }, { status: 502 });
  }
}

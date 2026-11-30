import type {
  Assessment,
  InvestigationDraft,
  PublicReportSnapshot,
} from "./types";
import { ASSESSMENT_LABELS } from "./types";
import { validatePublicHttpsUrl } from "./validation";
import type { PublicReportClaim, SubmissionType } from "./types";

export const BASE_LIMITATIONS = [
  "TRACE does not automatically determine whether a claim is true. The assessment shown is the investigator's stated conclusion based on the material in this report.",
  "Sources added by a user or returned by a retrieval service are not independently verified by TRACE unless the report explicitly says so.",
  "No provenance credential or C2PA validation was performed for this report. Missing metadata would not prove that media is inauthentic.",
  "This report may omit relevant context, inaccessible sources or later corrections. Re-check the cited material before relying on it.",
];

export function buildReportSnapshot(
  draft: InvestigationDraft,
  now = new Date().toISOString(),
): PublicReportSnapshot {
  const citationsByClaim = new Map(
    draft.claims.map((claim) => [
      claim.id,
      draft.evidence
        .filter((item) => item.claimId === claim.id)
        .map((item) => ({
          title: item.title.trim(),
          url: item.url.trim(),
          publisher: item.publisher.trim() || "Publisher not supplied",
          publishedAt: item.publishedAt || null,
          relationship: item.relation,
          excerpt: item.excerpt.trim(),
          // In the published snapshot every browser-provided citation is shown as user-supplied.
          // A local client cannot attest that a retrieval service really produced it.
          origin: "user_submitted" as const,
          reviewStatus: "unverified" as const,
        })),
    ]),
  );

  const safeSummary = draft.executiveSummary.trim() ||
    "No executive conclusion has been supplied. This report records claims and source material for further review.";
  const customLimitations = draft.limitations
    .split(/\n+/)
    .map((item) => item.trim())
    .filter(Boolean)
    .slice(0, 10);

  return {
    schemaVersion: 1,
    title: draft.title.trim() || "Untitled investigation",
    summary: safeSummary,
    overallAssessment: draft.overallAssessment,
    overallExplanation: draft.overallExplanation.trim(),
    submissionType: draft.submissionType,
    // The original submission and its URL are excluded by default. A source
    // link is included only after the investigator explicitly opts in.
    sourceUrl: draft.discloseSourceUrl && draft.sourceUrl ? draft.sourceUrl : null,
    claims: draft.claims
      .filter((claim) => claim.text.trim())
      .map((claim) => ({
        text: claim.text.trim(),
        assessment: claim.assessment,
        explanation: claim.explanation.trim(),
        citations: citationsByClaim.get(claim.id) ?? [],
      })),
    limitations: [...BASE_LIMITATIONS, ...customLimitations],
    methodology:
      "Claims are user-reviewed. Evidence is shown with its supplied or retrieved origin and is not silently promoted to verified fact. No automated truth score is produced. TRACE keeps the investigator's assessment distinct from what each cited source reports.",
    provenance: {
      status: "not_inspected",
      explanation:
        "No file was uploaded for server-side inspection. C2PA credentials, metadata consistency and media authenticity were not assessed.",
    },
    timeline: [
      {
        label: "Investigation draft created",
        timestamp: draft.createdAt,
        note: "Timestamp recorded by the submitting device; not independently authenticated.",
      },
      {
        label: "Report last updated",
        timestamp: now,
        note: "Timestamp generated when this report snapshot was prepared.",
      },
    ],
    createdAt: draft.createdAt,
    updatedAt: now,
    authorLabel: "TRACE investigator",
  };
}

const ASSESSMENT_VALUES: Assessment[] = [
  "supported", "contradicted", "partial", "misleading", "unverified", "insufficient", "not_assessed",
];
const SUBMISSION_TYPES: SubmissionType[] = ["text", "url", "image", "document", "video"];

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function boundedString(value: unknown, maximum: number, minimum = 0): value is string {
  return typeof value === "string" && value.length >= minimum && value.length <= maximum;
}

/** Validate untrusted JSON from a shared-report RPC before it reaches a page. */
export function parsePublicReportSnapshot(value: unknown): PublicReportSnapshot | null {
  if (!isRecord(value) || value.schemaVersion !== 1) return null;
  if (!boundedString(value.title, 240, 1) || !boundedString(value.summary, 2_000)) return null;
  if (!ASSESSMENT_VALUES.includes(value.overallAssessment as Assessment)) return null;
  if (!boundedString(value.overallExplanation, 1_200)) return null;
  if (!SUBMISSION_TYPES.includes(value.submissionType as SubmissionType)) return null;
  let sourceUrl: string | null = null;
  if (value.sourceUrl !== null) {
    if (!boundedString(value.sourceUrl, 2_048, 1) || !validatePublicHttpsUrl(value.sourceUrl).valid) return null;
    sourceUrl = value.sourceUrl;
  }
  if (!Array.isArray(value.claims) || value.claims.length < 1 || value.claims.length > 12) return null;
  const claims: PublicReportClaim[] = [];
  let citationCount = 0;
  for (const rawClaim of value.claims) {
    if (!isRecord(rawClaim) || !boundedString(rawClaim.text, 2_000, 1)) return null;
    if (!ASSESSMENT_VALUES.includes(rawClaim.assessment as Assessment)) return null;
    if (!boundedString(rawClaim.explanation, 1_200)) return null;
    if (!Array.isArray(rawClaim.citations) || rawClaim.citations.length > 40) return null;
    const citations: PublicReportClaim["citations"] = [];
    for (const rawCitation of rawClaim.citations) {
      if (!isRecord(rawCitation)) return null;
      if (!boundedString(rawCitation.title, 400, 1) || !boundedString(rawCitation.url, 2_048, 1)) return null;
      if (!validatePublicHttpsUrl(rawCitation.url).valid) return null;
      if (!boundedString(rawCitation.publisher, 200)) return null;
      if (rawCitation.publishedAt !== null && !boundedString(rawCitation.publishedAt, 80)) return null;
      if (rawCitation.relationship !== "supports" && rawCitation.relationship !== "contradicts" && rawCitation.relationship !== "context") return null;
      if (!boundedString(rawCitation.excerpt, 1_500)) return null;
      citations.push({
        title: rawCitation.title,
        url: rawCitation.url,
        publisher: rawCitation.publisher,
        publishedAt: rawCitation.publishedAt as string | null,
        relationship: rawCitation.relationship,
        excerpt: rawCitation.excerpt,
        origin: rawCitation.origin === "google_factcheck_api" ? "google_factcheck_api" : "user_submitted",
        reviewStatus: "unverified",
      });
      citationCount += 1;
      if (citationCount > 40) return null;
    }
    claims.push({
      text: rawClaim.text,
      assessment: rawClaim.assessment as Assessment,
      explanation: rawClaim.explanation,
      citations,
    });
  }
  if (!Array.isArray(value.limitations) || value.limitations.length > 14 ||
      !value.limitations.every((item) => boundedString(item, 1_500))) return null;
  if (!boundedString(value.methodology, 2_000)) return null;
  if (!isRecord(value.provenance) || value.provenance.status !== "not_inspected" ||
      !boundedString(value.provenance.explanation, 1_000, 1)) return null;
  if (!Array.isArray(value.timeline) || value.timeline.length > 10) return null;
  const timeline: PublicReportSnapshot["timeline"] = [];
  for (const event of value.timeline) {
    if (!isRecord(event) || !boundedString(event.label, 120, 1) ||
        !boundedString(event.timestamp, 80, 1) || !boundedString(event.note, 500)) return null;
    timeline.push({ label: event.label, timestamp: event.timestamp, note: event.note });
  }
  if (!boundedString(value.createdAt, 80, 1) || !boundedString(value.updatedAt, 80, 1)) return null;

  return {
    schemaVersion: 1,
    title: value.title,
    summary: value.summary,
    overallAssessment: value.overallAssessment as Assessment,
    overallExplanation: value.overallExplanation,
    submissionType: value.submissionType as SubmissionType,
    sourceUrl,
    claims,
    limitations: value.limitations as string[],
    methodology: value.methodology,
    provenance: { status: "not_inspected", explanation: value.provenance.explanation },
    timeline,
    createdAt: value.createdAt,
    updatedAt: value.updatedAt,
    authorLabel: "TRACE investigator",
  };
}

export function canPublishAssessment(
  assessment: Assessment,
  explanation: string,
  citationCount: number,
): boolean {
  if (assessment === "not_assessed") return true;
  if (!explanation.trim()) return false;
  if (assessment === "supported" || assessment === "contradicted" || assessment === "partial" || assessment === "misleading") {
    return citationCount > 0;
  }
  return true;
}

export function reportAssessmentLabel(assessment: Assessment): string {
  return ASSESSMENT_LABELS[assessment];
}

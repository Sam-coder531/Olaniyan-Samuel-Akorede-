import test from "node:test";
import assert from "node:assert/strict";
import type { InvestigationDraft } from "../types";
import { buildReportSnapshot, canPublishAssessment, parsePublicReportSnapshot } from "../report";

function draft(overrides: Partial<InvestigationDraft> = {}): InvestigationDraft {
  const createdAt = "2026-11-30T00:00:00.000Z";
  return {
    id: "local-test",
    title: "Review a public notice",
    submissionType: "text",
    submissionText: "A private original submission that must not enter a shared report.",
    sourceUrl: "https://example.org/notice",
    fileName: "",
    fileMimeType: "",
    fileSize: 0,
    fileSha256: "",
    claims: [{ id: "claim-1", text: "The notice begins on Friday.", assessment: "unverified", explanation: "The supplied material is not enough to establish the date." }],
    evidence: [{ id: "source-1", claimId: "claim-1", title: "Public page", url: "https://example.org/notice", publisher: "Example publisher", publishedAt: "2026-11-29", excerpt: "The notice is dated Sunday.", relation: "context", origin: "google_factcheck_api", reviewStatus: "unverified" }],
    executiveSummary: "This is a user-authored summary.",
    overallAssessment: "unverified",
    overallExplanation: "One public source is not enough to settle the claim.",
    correctionNote: "",
    limitations: "The original screenshot was not provided.",
    visibility: "private",
    discloseSourceUrl: false,
    shareToken: "",
    savedInvestigationId: "",
    createdAt,
    updatedAt: createdAt,
    lastSavedAt: "",
    ...overrides,
  };
}

test("report snapshots exclude original submission and omit source URLs by default", () => {
  const snapshot = buildReportSnapshot(draft(), "2026-11-30T01:00:00.000Z");
  assert.equal(snapshot.sourceUrl, null);
  assert.equal("submissionText" in snapshot, false);
  assert.equal("originalSubmission" in snapshot, false);
  assert.equal(snapshot.overallExplanation, "One public source is not enough to settle the claim.");
  assert.equal(snapshot.claims[0]?.citations[0]?.origin, "user_submitted");
  assert.equal(snapshot.claims[0]?.citations[0]?.reviewStatus, "unverified");
  assert.ok(snapshot.limitations.length >= 4);
});

test("source disclosure is explicit and public report snapshots pass strict parsing", () => {
  const snapshot = buildReportSnapshot(draft({ discloseSourceUrl: true }), "2026-11-30T01:00:00.000Z");
  const parsed = parsePublicReportSnapshot(snapshot);
  assert.ok(parsed);
  assert.equal(parsed?.sourceUrl, "https://example.org/notice");
  assert.equal(parsed?.authorLabel, "TRACE investigator");
});

test("public snapshot parsing rejects unsafe URLs, unknown labels and malformed citations", () => {
  const base = buildReportSnapshot(draft(), "2026-11-30T01:00:00.000Z");
  assert.equal(parsePublicReportSnapshot({ ...base, sourceUrl: "javascript:alert(1)" }), null);
  assert.equal(parsePublicReportSnapshot({ ...base, overallAssessment: "certainly_true" }), null);
  const unsafeCitation = {
    ...base,
    claims: [{ ...base.claims[0]!, citations: [{ ...base.claims[0]!.citations[0]!, url: "http://example.org" }] }],
  };
  assert.equal(parsePublicReportSnapshot(unsafeCitation), null);
  assert.equal(parsePublicReportSnapshot({ ...base, timeline: [{ timestamp: "y", note: "z" }, ...base.timeline] }), null);
});

test("assessment publication requires explanation and evidence for factual conclusions", () => {
  assert.equal(canPublishAssessment("not_assessed", "", 0), true);
  assert.equal(canPublishAssessment("unverified", "More information is needed.", 0), true);
  assert.equal(canPublishAssessment("supported", "", 1), false);
  assert.equal(canPublishAssessment("supported", "The source supports the date.", 0), false);
  assert.equal(canPublishAssessment("supported", "The source supports the date.", 1), true);
});

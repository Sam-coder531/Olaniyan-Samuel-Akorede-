import test from "node:test";
import assert from "node:assert/strict";
import type { InvestigationDraft } from "../types";
import { parseStoredInvestigation, parseStoredInvestigations } from "../local-store";

const validDraft: InvestigationDraft = {
  id: "draft-1", title: "A private draft", submissionType: "text", submissionText: "A statement under review.",
  sourceUrl: "", fileName: "", fileMimeType: "", fileSize: 0, fileSha256: "", claims: [], evidence: [],
  executiveSummary: "", overallAssessment: "not_assessed", overallExplanation: "", correctionNote: "", limitations: "", visibility: "private",
  discloseSourceUrl: false, shareToken: "", savedInvestigationId: "", createdAt: "2026-11-30T00:00:00.000Z",
  updatedAt: "2026-11-30T00:00:00.000Z", lastSavedAt: "",
};

test("local draft parsing accepts current drafts and migrates a missing explanation field", () => {
  const parsed = parseStoredInvestigation(validDraft);
  assert.equal(parsed?.id, validDraft.id);
  assert.equal(parseStoredInvestigation({ ...validDraft, overallExplanation: undefined })?.overallExplanation, "");
});

test("local draft parsing drops malformed objects and rejects unsafe evidence links", () => {
  assert.equal(parseStoredInvestigation({ ...validDraft, claims: "not-an-array" }), null);
  const unsafeEvidence = {
    ...validDraft,
    claims: [{ id: "claim-1", text: "A claim", assessment: "not_assessed", explanation: "" }],
    evidence: [{ id: "source-1", claimId: "claim-1", title: "Unsafe", url: "javascript:alert(1)", publisher: "", publishedAt: "", excerpt: "", relation: "context", origin: "user_submitted", reviewStatus: "reviewed_by_human" }],
  };
  assert.equal(parseStoredInvestigation(unsafeEvidence), null);
  assert.deepEqual(parseStoredInvestigations([validDraft, null, unsafeEvidence]).map((item) => item.id), ["draft-1"]);
});

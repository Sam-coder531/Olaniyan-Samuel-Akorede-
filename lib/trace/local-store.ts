import type { Assessment, EvidenceDraft, EvidenceRelation, InvestigationDraft, SubmissionType, Visibility } from "./types";
import { MAX_TEXT_LENGTH, MAX_UPLOAD_BYTES, validatePublicHttpsUrl } from "./validation";

const STORAGE_KEY = "trace.local-investigations.v1";
const MAX_DRAFTS = 40;
const MAX_STORAGE_CHARACTERS = 2_000_000;
const ASSESSMENTS: Assessment[] = ["supported", "contradicted", "partial", "misleading", "unverified", "insufficient", "not_assessed"];
const SUBMISSION_TYPES: SubmissionType[] = ["text", "url", "image", "document", "video"];
const RELATIONS: EvidenceRelation[] = ["supports", "contradicts", "context"];
const VISIBILITIES: Visibility[] = ["private", "unlisted", "public"];

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function text(value: unknown, maximum: number, allowEmpty = true): value is string {
  return typeof value === "string" && value.length <= maximum && (allowEmpty || value.trim().length > 0);
}

function validDate(value: unknown, allowEmpty = false): value is string {
  return typeof value === "string" && value.length <= 80 && (allowEmpty && value === "" || Number.isFinite(Date.parse(value)));
}

function parseClaim(value: unknown): InvestigationDraft["claims"][number] | null {
  if (!isRecord(value) || !text(value.id, 120, false) || !text(value.text, 2_000) ||
      !ASSESSMENTS.includes(value.assessment as Assessment) || !text(value.explanation, 1_200)) return null;
  return {
    id: value.id,
    text: value.text,
    assessment: value.assessment as Assessment,
    explanation: value.explanation,
  };
}

function parseEvidence(value: unknown, claimIds: Set<string>): EvidenceDraft | null {
  if (!isRecord(value) || !text(value.id, 120, false) || !text(value.claimId, 120, false) || !claimIds.has(value.claimId)) return null;
  if (!text(value.title, 400, false) || !text(value.url, 2_048, false) || !validatePublicHttpsUrl(value.url).valid) return null;
  if (!text(value.publisher, 200) || !text(value.publishedAt, 80) || !text(value.excerpt, 1_500)) return null;
  if (!RELATIONS.includes(value.relation as EvidenceRelation)) return null;
  return {
    id: value.id,
    claimId: value.claimId,
    title: value.title,
    url: value.url,
    publisher: value.publisher,
    publishedAt: value.publishedAt,
    excerpt: value.excerpt,
    relation: value.relation as EvidenceRelation,
    // Data read from local storage cannot claim a verified or service-retrieved status.
    origin: "user_submitted",
    reviewStatus: "unverified",
  };
}

export function parseStoredInvestigation(value: unknown): InvestigationDraft | null {
  if (!isRecord(value)) return null;
  if (!text(value.id, 120, false) || !text(value.title, 140) || !SUBMISSION_TYPES.includes(value.submissionType as SubmissionType)) return null;
  if (!text(value.submissionText, MAX_TEXT_LENGTH) || !text(value.sourceUrl, 2_048) || !text(value.fileName, 240) || !text(value.fileMimeType, 120)) return null;
  if (typeof value.fileSize !== "number" || !Number.isInteger(value.fileSize) || value.fileSize < 0 || value.fileSize > MAX_UPLOAD_BYTES) return null;
  if (!text(value.fileSha256, 64) || (value.fileSha256 !== "" && !/^[a-f0-9]{64}$/i.test(value.fileSha256))) return null;
  if (!Array.isArray(value.claims) || value.claims.length > 12 || !Array.isArray(value.evidence) || value.evidence.length > 40) return null;
  const claims = value.claims.map(parseClaim);
  if (claims.some((claim) => claim === null)) return null;
  const claimList = claims as InvestigationDraft["claims"];
  const claimIds = new Set(claimList.map((claim) => claim.id));
  if (claimIds.size !== claimList.length) return null;
  const evidence = value.evidence.map((item) => parseEvidence(item, claimIds));
  if (evidence.some((item) => item === null)) return null;
  const overallExplanation = value.overallExplanation ?? "";
  const correctionNote = value.correctionNote ?? "";
  if (!text(value.executiveSummary, 2_000) || !ASSESSMENTS.includes(value.overallAssessment as Assessment)) return null;
  if (!text(overallExplanation, 1_200) || !text(correctionNote, 1_000) || !text(value.limitations, 1_500)) return null;
  if (!VISIBILITIES.includes(value.visibility as Visibility) || typeof value.discloseSourceUrl !== "boolean") return null;
  if (!text(value.shareToken, 80) || !text(value.savedInvestigationId, 120)) return null;
  if (!validDate(value.createdAt) || !validDate(value.updatedAt) || !validDate(value.lastSavedAt, true)) return null;

  return {
    id: value.id,
    title: value.title,
    submissionType: value.submissionType as SubmissionType,
    submissionText: value.submissionText,
    sourceUrl: value.sourceUrl,
    fileName: value.fileName,
    fileMimeType: value.fileMimeType,
    fileSize: value.fileSize,
    fileSha256: value.fileSha256,
    claims: claimList,
    evidence: evidence as EvidenceDraft[],
    executiveSummary: value.executiveSummary,
    overallAssessment: value.overallAssessment as Assessment,
    overallExplanation,
    correctionNote,
    limitations: value.limitations,
    visibility: value.visibility as Visibility,
    discloseSourceUrl: value.discloseSourceUrl,
    shareToken: value.shareToken,
    savedInvestigationId: value.savedInvestigationId,
    createdAt: value.createdAt,
    updatedAt: value.updatedAt,
    lastSavedAt: value.lastSavedAt,
  };
}

export function parseStoredInvestigations(value: unknown): InvestigationDraft[] {
  if (!Array.isArray(value)) return [];
  return value.slice(0, MAX_DRAFTS).map(parseStoredInvestigation).filter((draft): draft is InvestigationDraft => draft !== null);
}

export function readLocalInvestigations(): InvestigationDraft[] {
  if (typeof window === "undefined") return [];
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    if (!value || value.length > MAX_STORAGE_CHARACTERS) return [];
    return parseStoredInvestigations(JSON.parse(value));
  } catch {
    return [];
  }
}

export function writeLocalInvestigation(draft: InvestigationDraft): boolean {
  if (typeof window === "undefined") return false;
  const safeDraft = parseStoredInvestigation(draft);
  if (!safeDraft) return false;
  try {
    const existing = readLocalInvestigations().filter((item) => item.id !== safeDraft.id);
    existing.unshift({ ...safeDraft, updatedAt: new Date().toISOString() });
    let serialized = JSON.stringify(existing.slice(0, MAX_DRAFTS));
    while (serialized.length > MAX_STORAGE_CHARACTERS && existing.length > 1) {
      existing.pop();
      serialized = JSON.stringify(existing);
    }
    if (serialized.length > MAX_STORAGE_CHARACTERS) return false;
    window.localStorage.setItem(STORAGE_KEY, serialized);
    return true;
  } catch {
    return false;
  }
}

export function deleteLocalInvestigation(id: string): boolean {
  if (typeof window === "undefined") return false;
  try {
    const remaining = readLocalInvestigations().filter((item) => item.id !== id);
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(remaining));
    return true;
  } catch {
    return false;
  }
}

export function clearLocalInvestigations(): boolean {
  if (typeof window === "undefined") return false;
  try {
    window.localStorage.removeItem(STORAGE_KEY);
    return true;
  } catch {
    return false;
  }
}

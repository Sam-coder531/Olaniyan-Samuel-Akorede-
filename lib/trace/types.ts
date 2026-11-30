export type SubmissionType = "text" | "url" | "image" | "document" | "video";
export type Visibility = "private" | "unlisted" | "public";
export type Assessment =
  | "supported"
  | "contradicted"
  | "partial"
  | "misleading"
  | "unverified"
  | "insufficient"
  | "not_assessed";
export type EvidenceRelation = "supports" | "contradicts" | "context";
export type EvidenceOrigin = "user_submitted" | "google_factcheck_api";

export interface ClaimDraft {
  id: string;
  text: string;
  assessment: Assessment;
  explanation: string;
}

export interface EvidenceDraft {
  id: string;
  claimId: string;
  title: string;
  url: string;
  publisher: string;
  publishedAt: string;
  excerpt: string;
  relation: EvidenceRelation;
  origin: EvidenceOrigin;
  reviewStatus: "unverified";
}

export interface InvestigationDraft {
  id: string;
  title: string;
  submissionType: SubmissionType;
  submissionText: string;
  sourceUrl: string;
  fileName: string;
  fileMimeType: string;
  fileSize: number;
  fileSha256: string;
  claims: ClaimDraft[];
  evidence: EvidenceDraft[];
  executiveSummary: string;
  overallAssessment: Assessment;
  overallExplanation: string;
  correctionNote: string;
  limitations: string;
  visibility: Visibility;
  discloseSourceUrl: boolean;
  shareToken: string;
  savedInvestigationId: string;
  createdAt: string;
  updatedAt: string;
  lastSavedAt: string;
}

export interface PublicReportClaim {
  text: string;
  assessment: Assessment;
  explanation: string;
  citations: Array<{
    title: string;
    url: string;
    publisher: string;
    publishedAt: string | null;
    relationship: EvidenceRelation;
    excerpt: string;
    origin: EvidenceOrigin;
    reviewStatus: "unverified";
  }>;
}

export interface PublicReportSnapshot {
  schemaVersion: 1;
  title: string;
  summary: string;
  overallAssessment: Assessment;
  overallExplanation: string;
  submissionType: SubmissionType;
  sourceUrl: string | null;
  claims: PublicReportClaim[];
  limitations: string[];
  methodology: string;
  provenance: {
    status: "not_inspected";
    explanation: string;
  };
  timeline: Array<{ label: string; timestamp: string; note: string }>;
  createdAt: string;
  updatedAt: string;
  authorLabel: "TRACE investigator";
}

export interface FactCheckResult {
  claimText: string;
  claimant: string | null;
  claimDate: string | null;
  title: string;
  publisher: string;
  publisherSite: string | null;
  url: string;
  reviewDate: string | null;
  rating: string | null;
  retrievedAt: string;
  origin: "google_factcheck_api";
  reviewStatus: "unverified";
}

export const ASSESSMENT_LABELS: Record<Assessment, string> = {
  supported: "Supported by available evidence",
  contradicted: "Contradicted by available evidence",
  partial: "Partially supported",
  misleading: "Misleading or missing important context",
  unverified: "Unverified",
  insufficient: "Insufficient evidence",
  not_assessed: "Not assessed",
};

export const ASSESSMENT_OPTIONS: Assessment[] = [
  "supported",
  "contradicted",
  "partial",
  "misleading",
  "unverified",
  "insufficient",
  "not_assessed",
];

export const EVIDENCE_RELATION_LABELS: Record<EvidenceRelation, string> = {
  supports: "Supports the claim",
  contradicts: "Contradicts the claim",
  context: "Adds context",
};

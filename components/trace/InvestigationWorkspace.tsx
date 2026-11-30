"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Check,
  CircleAlert,
  CircleCheck,
  ClipboardCopy,
  Cloud,
  Download,
  ExternalLink,
  FileImage,
  FileSearch,
  FileText,
  Globe2,
  Info,
  Link2,
  LoaderCircle,
  LockKeyhole,
  Plus,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
  Video,
} from "lucide-react";
import { useAuth } from "@/components/trace/AuthProvider";
import { StatusPill } from "@/components/trace/StatusPill";
import { BASE_LIMITATIONS, buildReportSnapshot, canPublishAssessment } from "@/lib/trace/report";
import { extractClaimCandidates, makeId, toClaimDrafts } from "@/lib/trace/claims";
import { deleteLocalInvestigation, readLocalInvestigations, writeLocalInvestigation } from "@/lib/trace/local-store";
import {
  MAX_TEXT_LENGTH,
  MAX_UPLOAD_BYTES,
  needsCitationForAssessment,
  validatePublicHttpsUrl,
  validateUploadSignature,
} from "@/lib/trace/validation";
import {
  ASSESSMENT_LABELS,
  ASSESSMENT_OPTIONS,
  EVIDENCE_RELATION_LABELS,
  type Assessment,
  type EvidenceDraft,
  type EvidenceRelation,
  type FactCheckResult,
  type InvestigationDraft,
  type SubmissionType,
  type Visibility,
} from "@/lib/trace/types";

const steps = ["Submission", "Claims", "Evidence", "Report"];
const blankDraft = (): InvestigationDraft => ({
  id: "",
  title: "",
  submissionType: "text",
  submissionText: "",
  sourceUrl: "",
  fileName: "",
  fileMimeType: "",
  fileSize: 0,
  fileSha256: "",
  claims: [],
  evidence: [],
  executiveSummary: "",
  overallAssessment: "not_assessed",
  overallExplanation: "",
  correctionNote: "",
  limitations: "",
  visibility: "private",
  discloseSourceUrl: false,
  shareToken: "",
  savedInvestigationId: "",
  createdAt: "",
  updatedAt: "",
  lastSavedAt: "",
});

const inputChoices: Array<{ type: SubmissionType; label: string; icon: typeof FileText }> = [
  { type: "text", label: "Text claim", icon: FileText },
  { type: "url", label: "Web or social link", icon: Link2 },
  { type: "image", label: "Image or screenshot", icon: FileImage },
  { type: "document", label: "PDF document", icon: FileSearch },
  { type: "video", label: "Video link", icon: Video },
];

const assessmentGroups: Record<Assessment, string> = {
  supported: "tone-supported",
  contradicted: "tone-contradicted",
  partial: "tone-partial",
  misleading: "tone-misleading",
  unverified: "tone-unverified",
  insufficient: "tone-insufficient",
  not_assessed: "tone-not-assessed",
};

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function isAssessment(value: unknown): value is Assessment {
  return typeof value === "string" && ["supported", "contradicted", "partial", "misleading", "unverified", "insufficient", "not_assessed"].includes(value);
}

function isSubmissionType(value: unknown): value is SubmissionType {
  return typeof value === "string" && ["text", "url", "image", "document", "video"].includes(value);
}

function isVisibility(value: unknown): value is Visibility {
  return value === "private" || value === "unlisted" || value === "public";
}

function isEvidenceRelation(value: unknown): value is EvidenceRelation {
  return value === "supports" || value === "contradicts" || value === "context";
}

export function InvestigationWorkspace() {
  const { user, supabase, configured, loading: authLoading } = useAuth();
  const [draft, setDraft] = useState<InvestigationDraft>(blankDraft);
  const [step, setStep] = useState(0);
  const [clientReady, setClientReady] = useState(false);
  const [cloudDraftId, setCloudDraftId] = useState("");
  const [cloudLoadAttempted, setCloudLoadAttempted] = useState(false);
  const [cloudLoading, setCloudLoading] = useState(false);
  const [aiReady, setAiReady] = useState(false);
  const [factCheckReady, setFactCheckReady] = useState(false);
  const [aiConsent, setAiConsent] = useState(false);
  const [factCheckConsent, setFactCheckConsent] = useState(false);
  const [activeClaimId, setActiveClaimId] = useState("");
  const [factCheckResults, setFactCheckResults] = useState<FactCheckResult[]>([]);
  const [sourceForm, setSourceForm] = useState({ title: "", publisher: "", url: "", publishedAt: "", relation: "context" as EvidenceRelation, excerpt: "" });
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [localSaved, setLocalSaved] = useState(false);
  const [publishReviewed, setPublishReviewed] = useState(false);
  const [includeSourceUrl, setIncludeSourceUrl] = useState(false);
  const [reportLink, setReportLink] = useState("");

  useEffect(() => {
    const search = new URLSearchParams(window.location.search);
    const requestedId = search.get("draft");
    const localDraft = requestedId
      ? readLocalInvestigations().find((item) => item.id === requestedId)
      : undefined;
    if (localDraft) {
      setDraft({ ...blankDraft(), ...localDraft });
      setStep(localDraft.savedInvestigationId ? 3 : 1);
      setLocalSaved(true);
    } else {
      const now = new Date().toISOString();
      setDraft({ ...blankDraft(), id: makeId(), createdAt: now, updatedAt: now });
      if (requestedId) setCloudDraftId(requestedId);
    }
    setClientReady(true);
    if (process.env.NEXT_PUBLIC_TRACE_STATIC_PAGES === "true") return;
    fetch("/api/health", { cache: "no-store" })
      .then((response) => response.json())
      .then((health) => {
        setAiReady(health?.integrations?.aiClaimSuggestions === "configured");
        setFactCheckReady(health?.integrations?.publishedFactChecks === "configured");
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!clientReady || !cloudDraftId || cloudLoadAttempted || authLoading) return;
    if (!configured || !supabase || !user) {
      setError(configured ? "Sign in to open this cloud investigation. Your local drafts remain available in this browser." : "This investigation is a cloud record. Connect the dedicated TRACE workspace and sign in to open it.");
      return;
    }

    let alive = true;
    setCloudLoadAttempted(true);
    setCloudLoading(true);
    setError("");
    void (async () => {
      try {
        const [investigationResult, claimResult, evidenceResult, sourceResult, reportResult] = await Promise.all([
          supabase.from("investigations").select("id,title,submission_type,submission_text,source_url,source_metadata,visibility,created_at,updated_at").eq("id", cloudDraftId).maybeSingle(),
          supabase.from("investigation_claims").select("id,position,claim_text,assessment,explanation").eq("investigation_id", cloudDraftId).order("position", { ascending: true }),
          supabase.from("evidence_items").select("id,claim_id,source_id,relationship,excerpt").eq("investigation_id", cloudDraftId),
          supabase.from("evidence_sources").select("id,url,title,publisher,published_at").eq("investigation_id", cloudDraftId),
          supabase.from("investigation_reports").select("id,version,visibility,share_token,report_content,created_at,correction_note").eq("investigation_id", cloudDraftId).eq("is_current", true).maybeSingle(),
        ]);
        if (!alive) return;
        if (investigationResult.error || !investigationResult.data) throw new Error("The cloud investigation was not found or cannot be opened by this account.");
        if (claimResult.error || evidenceResult.error || sourceResult.error || reportResult.error) throw new Error("Some investigation details could not be loaded. Check the TRACE migration and owner-only access policies.");

        const row = investigationResult.data as {
          id: string; title: string; submission_type: string; submission_text: string | null;
          source_url: string | null; source_metadata: unknown; visibility: string; created_at: string; updated_at: string;
        };
        const metadata = row.source_metadata && typeof row.source_metadata === "object" ? row.source_metadata as Record<string, unknown> : {};
        const reportRow = reportResult.data as { share_token: string | null; report_content: unknown; created_at: string; correction_note: string } | null;
        const reportContent = reportRow?.report_content && typeof reportRow.report_content === "object"
          ? reportRow.report_content as Record<string, unknown>
          : {};
        const sourceById = new Map((sourceResult.data ?? []).map((source) => [source.id, source]));
        const claims = (claimResult.data ?? []).map((claim) => ({
          id: claim.id,
          text: claim.claim_text,
          assessment: isAssessment(claim.assessment) ? claim.assessment : "not_assessed" as Assessment,
          explanation: claim.explanation ?? "",
        }));
        const evidence: EvidenceDraft[] = (evidenceResult.data ?? []).flatMap((item) => {
          const source = sourceById.get(item.source_id);
          if (!source || !isEvidenceRelation(item.relationship)) return [];
          return [{
            id: item.id,
            claimId: item.claim_id,
            title: source.title,
            url: source.url,
            publisher: source.publisher ?? "",
            publishedAt: source.published_at ?? "",
            excerpt: item.excerpt ?? "",
            relation: item.relationship,
            origin: "user_submitted",
            reviewStatus: "unverified",
          }];
        });
        const disclosure = Array.isArray(reportContent.limitations) ? reportContent.limitations.filter((item): item is string => typeof item === "string") : [];
        const now = new Date().toISOString();
        const restored: InvestigationDraft = {
          ...blankDraft(),
          id: row.id,
          title: row.title,
          submissionType: isSubmissionType(row.submission_type) ? row.submission_type : "text",
          submissionText: row.submission_text ?? "",
          sourceUrl: row.source_url ?? "",
          fileName: typeof metadata.file_name === "string" ? metadata.file_name.slice(0, 240) : "",
          fileMimeType: typeof metadata.mime_type === "string" ? metadata.mime_type.slice(0, 120) : "",
          fileSize: typeof metadata.size_bytes === "number" ? Math.max(0, Math.min(metadata.size_bytes, MAX_UPLOAD_BYTES)) : 0,
          fileSha256: typeof metadata.sha256 === "string" && /^[a-f0-9]{64}$/i.test(metadata.sha256) ? metadata.sha256 : "",
          claims,
          evidence,
          executiveSummary: typeof reportContent.summary === "string" ? reportContent.summary.slice(0, 2_000) : "",
          overallAssessment: isAssessment(reportContent.overallAssessment) ? reportContent.overallAssessment : "not_assessed",
          overallExplanation: typeof reportContent.overallExplanation === "string" ? reportContent.overallExplanation.slice(0, 1_200) : "",
          limitations: disclosure.slice(BASE_LIMITATIONS.length).slice(0, 10).join("\\n").slice(0, 1_500),
          visibility: isVisibility(row.visibility) ? row.visibility : "private",
          discloseSourceUrl: typeof reportContent.sourceUrl === "string" && reportContent.sourceUrl.startsWith("https://"),
          shareToken: reportRow?.share_token ?? "",
          savedInvestigationId: row.id,
          createdAt: row.created_at || now,
          updatedAt: row.updated_at || now,
          lastSavedAt: reportRow?.created_at || row.updated_at || now,
        };
        setDraft(restored);
        setStep(3);
        setLocalSaved(false);
        setCloudDraftId("");
      } catch (reason) {
        if (alive) setError(reason instanceof Error ? reason.message : "The cloud investigation could not be loaded.");
      } finally {
        if (alive) setCloudLoading(false);
      }
    })();
    return () => { alive = false; };
  }, [clientReady, cloudDraftId, cloudLoadAttempted, authLoading, configured, supabase, user]);

  useEffect(() => {
    if (!clientReady || cloudDraftId || !draft.id || !draft.createdAt) return;
    const timer = window.setTimeout(() => {
      setLocalSaved(writeLocalInvestigation(draft));
    }, 450);
    return () => window.clearTimeout(timer);
  }, [draft, clientReady]);

  const report = useMemo(() => (draft.id && draft.createdAt ? buildReportSnapshot(draft) : null), [draft]);
  const activeClaim = draft.claims.find((claim) => claim.id === activeClaimId) ?? draft.claims[0];
  const completeClaims = draft.claims.filter((claim) => claim.text.trim());
  const assessmentErrors = completeClaims.filter((claim) =>
    !canPublishAssessment(
      claim.assessment,
      claim.explanation,
      draft.evidence.filter((item) => item.claimId === claim.id).length,
    ),
  );
  const overallAssessmentNeedsEvidence = needsCitationForAssessment(draft.overallAssessment);
  const overallEvidenceCount = draft.evidence.filter((item) => completeClaims.some((claim) => claim.id === item.claimId)).length;
  const hasReportErrors = completeClaims.length === 0 || assessmentErrors.length > 0 ||
    (draft.overallAssessment !== "not_assessed" && (!draft.overallExplanation.trim() || (overallAssessmentNeedsEvidence && overallEvidenceCount === 0)));

  function updateDraft<K extends keyof InvestigationDraft>(key: K, value: InvestigationDraft[K]) {
    setDraft((current) => ({ ...current, [key]: value, updatedAt: new Date().toISOString() }));
  }

  function setClaimValue(id: string, key: "text" | "explanation" | "assessment", value: string) {
    setDraft((current) => ({
      ...current,
      updatedAt: new Date().toISOString(),
      claims: current.claims.map((claim) => claim.id === id
        ? { ...claim, [key]: value }
        : claim),
    }));
  }

  function saveLocally(message = "Draft saved on this device.") {
    if (!draft.id) return false;
    const saved = writeLocalInvestigation({ ...draft, updatedAt: new Date().toISOString() });
    setLocalSaved(saved);
    setNotice(saved ? message : "This browser could not save the draft. Check available local storage space.");
    return saved;
  }

  function goBack() {
    setError("");
    setNotice("");
    setStep((current) => Math.max(0, current - 1));
  }

  function continueFromSubmission() {
    setError("");
    setNotice("");
    if (draft.title.trim().length < 3) {
      setError("Add an investigation title with at least 3 characters.");
      return;
    }
    if (draft.title.trim().length > 140) {
      setError("Keep the title to 140 characters or fewer.");
      return;
    }
    if (draft.submissionType === "text") {
      const text = draft.submissionText.trim();
      if (text.length < 8) {
        setError("Add at least 8 characters of claim text.");
        return;
      }
      if (text.length > MAX_TEXT_LENGTH) {
        setError(`Text is limited to ${MAX_TEXT_LENGTH.toLocaleString()} characters.`);
        return;
      }
      const candidateClaims = extractClaimCandidates(text, 8);
      setDraft((current) => ({ ...current, claims: toClaimDrafts(candidateClaims), updatedAt: new Date().toISOString() }));
    } else if (draft.submissionType === "url" || draft.submissionType === "video") {
      const result = validatePublicHttpsUrl(draft.sourceUrl);
      if (!result.valid) {
        setError(result.reason ?? "Enter a valid HTTPS URL.");
        return;
      }
      if (!completeClaims.length) {
        setDraft((current) => ({ ...current, claims: toClaimDrafts([]), updatedAt: new Date().toISOString() }));
      }
    } else if (!draft.fileName || !draft.fileSha256) {
      setError("Choose a supported file and let the browser verify its signature and calculate a local SHA-256 digest.");
      return;
    }
    saveLocally("Private draft saved in this browser. No source page or file was uploaded.");
    setStep(1);
  }

  function continueFromClaims() {
    setError("");
    setNotice("");
    const claims = draft.claims.filter((claim) => claim.text.trim());
    if (!claims.length) {
      setError("Add at least one claim or question to investigate.");
      return;
    }
    if (claims.some((claim) => claim.text.trim().length > 2_000)) {
      setError("Each claim must be 2,000 characters or fewer.");
      return;
    }
    setDraft((current) => ({ ...current, claims, updatedAt: new Date().toISOString() }));
    if (!activeClaimId || !claims.some((claim) => claim.id === activeClaimId)) setActiveClaimId(claims[0].id);
    saveLocally("Claim edits saved locally. They have not been assessed by TRACE.");
    setStep(2);
  }

  async function handleFile(file: File | undefined) {
    setError("");
    setNotice("");
    if (!file) return;
    if (file.size > MAX_UPLOAD_BYTES) {
      setError("Files must be 10 MB or smaller.");
      return;
    }
    try {
      setBusy(true);
      const buffer = await file.arrayBuffer();
      const signature = new Uint8Array(buffer.slice(0, 16));
      const validation = validateUploadSignature(file, signature);
      if (!validation.valid) {
        setError(validation.reason ?? "This file format is not supported.");
        return;
      }
      const hashBuffer = await crypto.subtle.digest("SHA-256", buffer);
      const digest = Array.from(new Uint8Array(hashBuffer), (byte) => byte.toString(16).padStart(2, "0")).join("");
      setDraft((current) => ({
        ...current,
        submissionType: validation.kind ?? "image",
        fileName: file.name.slice(0, 240),
        fileMimeType: file.type,
        fileSize: file.size,
        fileSha256: digest,
        updatedAt: new Date().toISOString(),
      }));
      setNotice("File signature checked and SHA-256 calculated in your browser. The file was not uploaded or stored.");
    } catch {
      setError("This browser could not read the file for local validation.");
    } finally {
      setBusy(false);
    }
  }

  function addClaim() {
    if (draft.claims.length >= 12) {
      setError("A report can contain at most 12 claims.");
      return;
    }
    setError("");
    const next = { id: makeId(), text: "", assessment: "not_assessed" as Assessment, explanation: "" };
    setDraft((current) => ({ ...current, claims: [...current.claims, next], updatedAt: new Date().toISOString() }));
    setActiveClaimId(next.id);
  }

  function removeClaim(id: string) {
    setDraft((current) => ({
      ...current,
      claims: current.claims.filter((claim) => claim.id !== id),
      evidence: current.evidence.filter((item) => item.claimId !== id),
      updatedAt: new Date().toISOString(),
    }));
    if (activeClaimId === id) setActiveClaimId("");
  }

  async function requestAiSuggestions() {
    setError("");
    setNotice("");
    if (!aiReady) {
      setError("AI claim suggestions are not configured. Add claims manually or review the setup guide.");
      return;
    }
    if (!aiConsent) {
      setError("Confirm that you understand the text will be sent to the configured AI provider.");
      return;
    }
    if (!draft.submissionText.trim()) {
      setError("AI suggestions are available only for a text submission in this build.");
      return;
    }
    try {
      setBusy(true);
      const response = await fetch("/api/claims/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: draft.submissionText, consent: true }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error ?? "Claim suggestions could not be retrieved.");
      const suggestions = Array.isArray(payload.claims) ? payload.claims as string[] : [];
      if (!suggestions.length) throw new Error("The provider returned no usable claim suggestions.");
      setDraft((current) => ({ ...current, claims: toClaimDrafts(suggestions), updatedAt: new Date().toISOString() }));
      const ambiguity = Array.isArray(payload.ambiguityNotes) ? payload.ambiguityNotes.join(" · ") : "";
      setNotice(`AI suggestions are ready for your review. They are not findings.${ambiguity ? ` Note: ${ambiguity}` : ""}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Claim suggestions are unavailable.");
    } finally {
      setBusy(false);
    }
  }

  async function searchFactChecks() {
    setError("");
    setNotice("");
    if (!activeClaim?.text.trim()) {
      setError("Choose a claim with text before searching.");
      return;
    }
    if (!factCheckReady) {
      setError("Published fact-check search is not configured. Add a source manually or continue without retrieval.");
      return;
    }
    if (!factCheckConsent) {
      setError("Confirm that the selected claim may be sent to the configured fact-check search service.");
      return;
    }
    try {
      setBusy(true);
      const response = await fetch("/api/evidence/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ claim: activeClaim.text, consent: true }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error ?? "Published fact-check search is unavailable.");
      setFactCheckResults(Array.isArray(payload.results) ? payload.results as FactCheckResult[] : []);
      setNotice(payload.results?.length ? "Search results are references to published fact-checks; TRACE has not independently verified them." : "No matching published fact-checks were returned. This does not show that the claim is true or false.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Published fact-check search is unavailable.");
    } finally {
      setBusy(false);
    }
  }

  function addEvidence(result?: FactCheckResult) {
    setError("");
    if (draft.evidence.length >= 40) {
      setError("A report can contain at most 40 source citations.");
      return;
    }
    const claim = activeClaim;
    if (!claim) {
      setError("Add a claim before attaching evidence.");
      return;
    }
    const title = result?.title ?? sourceForm.title.trim();
    const url = result?.url ?? sourceForm.url.trim();
    if (!title || !url) {
      setError("Provide a source title and secure HTTPS URL.");
      return;
    }
    const validUrl = validatePublicHttpsUrl(url);
    if (!validUrl.valid) {
      setError(validUrl.reason ?? "Only public HTTPS source links are accepted.");
      return;
    }
    const entry: EvidenceDraft = {
      id: makeId(),
      claimId: claim.id,
      title: title.slice(0, 400),
      url,
      publisher: (result?.publisher ?? sourceForm.publisher).trim().slice(0, 200),
      publishedAt: result?.reviewDate ?? sourceForm.publishedAt,
      excerpt: result
        ? [result.claimText ? `Claim in publisher record: ${result.claimText}` : "", result.rating ? `Published rating: ${result.rating}` : ""].filter(Boolean).join("\n")
        : sourceForm.excerpt.trim().slice(0, 1_500),
      relation: result ? "context" : sourceForm.relation,
      origin: result?.origin ?? "user_submitted",
      reviewStatus: "unverified",
    };
    setDraft((current) => ({ ...current, evidence: [...current.evidence, entry], updatedAt: new Date().toISOString() }));
    if (!result) setSourceForm({ title: "", publisher: "", url: "", publishedAt: "", relation: "context", excerpt: "" });
    setNotice("Source added as unverified. TRACE has not confirmed the source or its conclusions.");
  }

  function removeEvidence(id: string) {
    setDraft((current) => ({ ...current, evidence: current.evidence.filter((item) => item.id !== id), updatedAt: new Date().toISOString() }));
  }

  async function saveReportToWorkspace() {
    setError("");
    setNotice("");
    if (hasReportErrors) {
      setError("Complete each claim assessment and attach citations to factual conclusions before saving this report.");
      return;
    }
    if (draft.savedInvestigationId && !draft.correctionNote.trim()) {
      setError("Add a short correction or update note before publishing a new version of this saved investigation.");
      return;
    }
    if (draft.visibility !== "private" && !publishReviewed) {
      setError("Confirm you reviewed the report for personal or sensitive information before sharing it.");
      return;
    }
    const token = draft.visibility === "private" ? "" : (draft.shareToken || crypto.randomUUID());
    const updatedDraft = {
      ...draft,
      shareToken: token,
      discloseSourceUrl: includeSourceUrl,
      updatedAt: new Date().toISOString(),
      lastSavedAt: new Date().toISOString(),
    };
    setDraft(updatedDraft);
    const savedLocally = writeLocalInvestigation(updatedDraft);
    setLocalSaved(savedLocally);
    const snapshot = buildReportSnapshot(updatedDraft, updatedDraft.updatedAt);
    const cloudClaims = updatedDraft.claims.filter((claim) => claim.text.trim());
    const cloudClaimIndexes = new Map(cloudClaims.map((claim, index) => [claim.id, index]));

    if (!supabase || !user) {
      setReportLink("");
      setNotice(
        draft.visibility === "private"
          ? "Report snapshot saved in this browser only. Connect a dedicated TRACE Supabase project and sign in to persist it across devices."
          : "This report is saved locally, but public and unlisted links require a configured TRACE workspace. No shareable link was created.",
      );
      return;
    }

    try {
      setBusy(true);
      const { data, error: rpcError } = await supabase.rpc("save_investigation", {
        p_investigation_id: updatedDraft.savedInvestigationId || null,
        p_title: updatedDraft.title.trim(),
        p_submission_type: updatedDraft.submissionType,
        p_submission_text: updatedDraft.submissionType === "text" ? updatedDraft.submissionText.trim() : null,
        p_source_url: updatedDraft.sourceUrl || null,
        p_source_metadata: updatedDraft.fileName
          ? { file_name: updatedDraft.fileName, mime_type: updatedDraft.fileMimeType, size_bytes: updatedDraft.fileSize, sha256: updatedDraft.fileSha256, processing: "local_hash_only_no_upload" }
          : {},
        p_claims: cloudClaims.map((claim) => ({ text: claim.text.trim(), assessment: claim.assessment, explanation: claim.explanation.trim() })),
        p_evidence: updatedDraft.evidence.flatMap((item) => {
          const claimIndex = cloudClaimIndexes.get(item.claimId);
          if (claimIndex === undefined) return [];
          return [{
            claim_index: claimIndex,
            title: item.title.trim(),
            url: item.url.trim(),
            publisher: item.publisher.trim() || "Publisher not supplied",
            published_at: item.publishedAt || null,
            excerpt: item.excerpt.trim().slice(0, 1_500),
            relation: item.relation,
            // The database function intentionally records every client-provided source as unverified.
            origin: "user_submitted",
          }];
        }),
        p_report_content: snapshot,
        p_visibility: updatedDraft.visibility,
        p_correction_note: updatedDraft.savedInvestigationId ? updatedDraft.correctionNote.trim() : "Initial report version.",
      });
      if (rpcError) throw rpcError;
      const result = data as { investigation_id?: string; share_token?: string | null; version?: number } | null;
      if (!result?.investigation_id) throw new Error("The TRACE database returned an unexpected save response.");
      const saved = {
        ...updatedDraft,
        savedInvestigationId: result.investigation_id,
        shareToken: result.share_token ?? "",
        correctionNote: "",
        lastSavedAt: new Date().toISOString(),
      };
      setDraft(saved);
      writeLocalInvestigation(saved);
      if (saved.visibility !== "private" && saved.shareToken) {
        const link = `${window.location.origin}/r/${saved.shareToken}`;
        setReportLink(link);
        setNotice(`Report version ${result.version ?? ""} saved to your TRACE workspace. Sharing is ${saved.visibility}.`);
      } else {
        setReportLink("");
        setNotice(`Private report version ${result.version ?? ""} saved to your TRACE workspace.`);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The report could not be saved to the TRACE workspace.");
    } finally {
      setBusy(false);
    }
  }

  function downloadReport() {
    if (!report) return;
    const snapshot = buildReportSnapshot({ ...draft, discloseSourceUrl: includeSourceUrl });
    const blob = new Blob([JSON.stringify(snapshot, null, 2)], { type: "application/json" });
    const objectUrl = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = objectUrl;
    anchor.download = `${(draft.title || "trace-investigation").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "trace-investigation"}.json`;
    anchor.click();
    URL.revokeObjectURL(objectUrl);
  }

  async function copyReportLink() {
    try {
      await navigator.clipboard.writeText(reportLink);
      setNotice("Share link copied.");
    } catch {
      setError("Could not access the clipboard. Copy the URL from the field.");
    }
  }

  function startNewInvestigation() {
    const now = new Date().toISOString();
    setDraft({ ...blankDraft(), id: makeId(), createdAt: now, updatedAt: now });
    setCloudDraftId("");
    setCloudLoadAttempted(false);
    setFactCheckResults([]);
    setError("");
    setNotice("");
    setStep(0);
  }

  if (!clientReady) {
    return <div className="investigation-page"><div className="workspace-shell workspace-loading"><div className="workspace-main"><LoaderCircle className="spin" size={22} /> Preparing your private workspace…</div></div></div>;
  }

  return (
    <div className="investigation-page">
      <div className="investigation-topline">
        <div>
          <p className="page-kicker">Evidence workspace</p>
          <h1>Start an investigation</h1>
          <p>Build a structured record from a claim, a public link or a local file. TRACE will not fetch submitted pages, upload your files or create an automatic truth verdict.</p>
        </div>
        <span className={`workspace-status${user && configured ? " connected" : ""}`}><span />{user && configured ? "Signed in · private workspace" : "Local draft · private by default"}</span>
      </div>

      <div className="workspace-shell">
        <aside className="workspace-rail">
          <p className="workspace-rail-label">Investigation steps</p>
          <div className="workspace-steps">
            {steps.map((label, index) => (
              <button key={label} type="button" className={`workspace-step${step === index ? " active" : ""}${step > index ? " complete" : ""}`} onClick={() => { if (index < step) { setError(""); setStep(index); } }} aria-current={step === index ? "step" : undefined}>
                <span className="step-index">{step > index ? <Check size={12} /> : `0${index + 1}`}</span><span>{label}</span>
              </button>
            ))}
          </div>
          <div className="workspace-rail-note"><strong><LockKeyhole size={13} /> Private until you decide</strong>Drafts are stored in this browser. Nothing is published automatically. Cloud saving requires an authenticated TRACE database.</div>
        </aside>

        <div className="workspace-main">
          {cloudLoading && <div className="alert-box" role="status"><LoaderCircle className="spin" size={15} />Loading your private cloud investigation…</div>}
          {error && <div className="alert-box error" role="alert"><CircleAlert size={15} />{error}</div>}
          {notice && <div className="alert-box" role="status"><Info size={15} />{notice}</div>}

          {step === 0 && (
            <section aria-labelledby="submission-heading">
              <div className="workspace-panel-heading"><div><h2 id="submission-heading">What are you investigating?</h2><p>Start with the material you encountered. This step records what you provide; it does not confirm it.</p></div><span className="heading-mark"><FileSearch size={17} /></span></div>
              <div className="form-field"><label htmlFor="investigation-title">Investigation title</label><input id="investigation-title" maxLength={140} placeholder="A short, neutral working title" value={draft.title} onChange={(event) => updateDraft("title", event.target.value)} /><p className="form-hint">Use neutral wording. Avoid naming private individuals unless essential.</p></div>
              <div className="input-type-grid" role="group" aria-label="Submission type">
                {inputChoices.map(({ type, label, icon: Icon }) => (
                  <button type="button" key={type} className={`input-type-card${draft.submissionType === type ? " active" : ""}`} onClick={() => { updateDraft("submissionType", type); setError(""); }}><Icon size={16} />{label}</button>
                ))}
              </div>
              {draft.submissionType === "text" && <div className="form-field"><label htmlFor="submission-text">Claim or passage</label><textarea id="submission-text" value={draft.submissionText} maxLength={MAX_TEXT_LENGTH} onChange={(event) => updateDraft("submissionText", event.target.value)} placeholder="Paste the exact wording you want to examine. Keep relevant attribution and context." /><p className="form-hint">Up to {MAX_TEXT_LENGTH.toLocaleString()} characters. Text is kept in this browser unless you later choose to save it to a connected TRACE workspace. {draft.submissionText.length.toLocaleString()} / {MAX_TEXT_LENGTH.toLocaleString()}</p></div>}
              {(draft.submissionType === "url" || draft.submissionType === "video") && <div className="form-field"><label htmlFor="source-url">Public HTTPS link</label><input id="source-url" inputMode="url" autoComplete="url" placeholder="https://…" value={draft.sourceUrl} onChange={(event) => updateDraft("sourceUrl", event.target.value)} /><p className="form-hint">Only public HTTPS addresses are accepted. TRACE does not fetch this page or follow redirects in this build; use it as a source reference and add the claim you want to check.</p></div>}
              {(draft.submissionType === "image" || draft.submissionType === "document") && <div className="form-field"><label>Image, screenshot or PDF</label>
                {draft.fileName ? <div className="file-ready"><div className="file-ready-main"><span>{draft.submissionType === "image" ? <FileImage size={15} /> : <FileText size={15} />}</span><div><strong>{draft.fileName}</strong><small>{draft.fileMimeType} · {formatBytes(draft.fileSize)} · local SHA-256 calculated</small></div></div><button className="remove-file" type="button" onClick={() => { setDraft((current) => ({ ...current, fileName: "", fileMimeType: "", fileSize: 0, fileSha256: "", updatedAt: new Date().toISOString() })); }}>Remove</button></div> : <label className="upload-dropzone"><input type="file" accept="image/jpeg,image/png,image/webp,application/pdf" onChange={(event) => void handleFile(event.target.files?.[0])} /><span><Upload size={19} /><strong>{busy ? "Checking file signature…" : "Choose a file"}</strong><small>JPEG, PNG, WebP or PDF · maximum 10 MB</small></span></label>}
                <p className="form-hint">The file is checked and hashed in your browser only. No OCR, image manipulation analysis, C2PA inspection, malware scan, cloud upload or file retention is performed.</p>
              </div>}
              <div className="input-disclosure"><ShieldCheck size={15} /><div><strong>What happens now:</strong> text is split into draft claim candidates using sentence boundaries. For links and files, you add claims yourself. No claim is treated as verified.</div></div>
              <div className="workspace-actions"><span className="form-hint">{localSaved ? "Draft saved on this device" : "Private draft · local browser storage"}</span><div className="workspace-actions-right"><button className="button button-dark" type="button" onClick={continueFromSubmission}>Review claims <ArrowRight size={15} /></button></div></div>
            </section>
          )}

          {step === 1 && (
            <section aria-labelledby="claims-heading">
              <div className="workspace-panel-heading"><div><h2 id="claims-heading">Review the claims</h2><p>Sentence splitting is only a draft aid. Edit, remove or add claims so each one is clear and independently checkable.</p></div><span className="heading-mark"><FileText size={17} /></span></div>
              {draft.claims.length === 0 ? <div className="empty-state"><div><span className="empty-state-icon"><Plus size={17} /></span><h3>No claims drafted yet</h3><p>This is expected for a URL or file. TRACE has not read the page or extracted file text. Add the exact claim or question you want to investigate.</p><button className="button button-outline button-small" type="button" onClick={addClaim}><Plus size={13} /> Add a claim</button></div></div> : <div className="claim-editor-list">{draft.claims.map((claim, index) => <div className="claim-editor" key={claim.id}><div className="claim-editor-head"><span>CLAIM {String(index + 1).padStart(2, "0")}</span><button type="button" className="icon-button" aria-label={`Remove claim ${index + 1}`} onClick={() => removeClaim(claim.id)}><Trash2 size={13} /></button></div><textarea value={claim.text} maxLength={2_000} onChange={(event) => setClaimValue(claim.id, "text", event.target.value)} placeholder="One specific, checkable statement" /><p className="form-hint">{claim.text.length.toLocaleString()} / 2,000 characters</p></div>)}</div>}
              <button className="button button-outline button-small" type="button" onClick={addClaim} style={{ marginTop: 12 }}><Plus size={13} /> Add another claim</button>
              <div className="ai-consent-box"><h3><Sparkles size={15} /> Optional AI claim suggestions</h3><p>{aiReady ? "If you opt in, only the submitted text is sent to the AI provider configured by the TRACE operator. AI suggestions can be incomplete or wrong; review every result. AI is not used to decide whether a claim is true." : "AI claim suggestions are not configured. You can complete this investigation by adding and editing claims manually."}</p>{aiReady && <><label className="checkbox-row"><input type="checkbox" checked={aiConsent} onChange={(event) => setAiConsent(event.target.checked)} />I understand this text will be sent to the configured AI service for claim-splitting suggestions.</label><button className="button button-outline button-small" type="button" disabled={busy || !aiConsent} onClick={() => void requestAiSuggestions()} style={{ marginTop: 11 }}>{busy ? <LoaderCircle className="spin" size={14} /> : <Sparkles size={14} />} Suggest claims with AI</button></>}</div>
              <div className="workspace-actions"><button className="button button-outline" type="button" onClick={goBack}><ArrowLeft size={15} /> Back</button><div className="workspace-actions-right"><button className="button button-dark" type="button" onClick={continueFromClaims}>Continue to evidence <ArrowRight size={15} /></button></div></div>
            </section>
          )}

          {step === 2 && (
            <section aria-labelledby="evidence-heading">
              <div className="workspace-panel-heading"><div><h2 id="evidence-heading">Collect relevant sources</h2><p>Attach sources to specific claims. A citation is not the same as independent verification; keep conflicts and limitations visible.</p></div><span className="heading-mark"><Globe2 size={17} /></span></div>
              {draft.claims.length > 0 && <div className="form-field"><label htmlFor="active-claim">Attach the next source to</label><select id="active-claim" value={activeClaimId || draft.claims[0]?.id || ""} onChange={(event) => setActiveClaimId(event.target.value)}>{draft.claims.filter((claim) => claim.text.trim()).map((claim, index) => <option key={claim.id} value={claim.id}>Claim {index + 1}: {claim.text.slice(0, 85)}{claim.text.length > 85 ? "…" : ""}</option>)}</select></div>}
              <div className="input-disclosure"><Info size={15} /><div>TRACE does not automatically browse arbitrary URLs. The source links you add are stored as citations only; verify them yourself before relying on them. Do not submit private or restricted pages.</div></div>
              <div className="source-add-card"><h3>Add a source manually</h3><div className="field-grid"><div className="form-field"><label htmlFor="source-title">Source title</label><input id="source-title" value={sourceForm.title} onChange={(event) => setSourceForm((current) => ({ ...current, title: event.target.value }))} placeholder="What is the source called?" maxLength={400} /></div><div className="form-field"><label htmlFor="source-publisher">Publisher or author (optional)</label><input id="source-publisher" value={sourceForm.publisher} onChange={(event) => setSourceForm((current) => ({ ...current, publisher: event.target.value }))} placeholder="Organisation or author" maxLength={200} /></div><div className="form-field"><label htmlFor="source-link">Secure source URL</label><input id="source-link" inputMode="url" value={sourceForm.url} onChange={(event) => setSourceForm((current) => ({ ...current, url: event.target.value }))} placeholder="https://…" maxLength={2_048} /></div><div className="form-field"><label htmlFor="source-date">Publication / review date (optional)</label><input id="source-date" type="date" value={sourceForm.publishedAt} onChange={(event) => setSourceForm((current) => ({ ...current, publishedAt: event.target.value }))} /></div></div><div className="field-grid"><div className="form-field"><label htmlFor="source-relation">Relationship to the claim</label><select id="source-relation" value={sourceForm.relation} onChange={(event) => setSourceForm((current) => ({ ...current, relation: event.target.value as EvidenceRelation }))}>{Object.entries(EVIDENCE_RELATION_LABELS).map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></div><div className="form-field"><label htmlFor="source-excerpt">Relevant excerpt or context (optional)</label><textarea id="source-excerpt" value={sourceForm.excerpt} maxLength={1_500} onChange={(event) => setSourceForm((current) => ({ ...current, excerpt: event.target.value }))} placeholder="Short quotation or note; attribute it accurately." /></div></div><button className="button button-outline button-small" type="button" onClick={() => addEvidence()}><Plus size={13} /> Add unverified citation</button></div>
              <div className="ai-consent-box"><h3><Search size={15} /> Search published fact-checks</h3><p>{factCheckReady ? "This sends only the selected claim to the configured Google Fact Check Tools API search endpoint. The results point to published reviews and are not independent TRACE verification." : "Published fact-check retrieval is not configured. You can add public sources manually or continue without it."}</p>{factCheckReady && <><label className="checkbox-row"><input type="checkbox" checked={factCheckConsent} onChange={(event) => setFactCheckConsent(event.target.checked)} />I consent to send this selected claim to the configured search service. Do not search private, personal or sensitive claims.</label><button className="button button-outline button-small" type="button" onClick={() => void searchFactChecks()} disabled={busy || !factCheckConsent || !activeClaim}>{busy ? <LoaderCircle className="spin" size={14} /> : <Search size={14} />} Search published fact-checks</button></>}</div>
              {factCheckResults.length > 0 && <div className="source-results"><p className="micro-label">RESULTS FROM GOOGLE FACT CHECK TOOLS API · NOT INDEPENDENTLY VERIFIED</p>{factCheckResults.map((result, index) => <article className="source-result-card" key={`${result.url}-${index}`}><div className="source-result-top"><div><div className="source-result-title">{result.title}</div><p>{result.publisher}{result.reviewDate ? ` · Review date ${result.reviewDate}` : ""}{result.rating ? ` · Published rating: ${result.rating}` : ""}</p></div><span className="source-origin">Search result</span></div><p>{result.claimText}</p><a href={result.url} target="_blank" rel="noopener noreferrer">Open published review <ExternalLink size={11} /></a><div style={{ marginTop: 10 }}><button className="button button-outline button-small" type="button" onClick={() => addEvidence(result)}><Plus size={12} /> Add as unverified citation</button></div></article>)}</div>}
              <div className="source-results"><p className="micro-label">ATTACHED SOURCES · {draft.evidence.length}</p>{draft.evidence.length === 0 ? <div className="empty-state"><div><span className="empty-state-icon"><Globe2 size={17} /></span><h3>No sources attached</h3><p>You can continue, but no conclusion should be drawn from the absence of sources. The report can remain unverified or inconclusive.</p></div></div> : draft.evidence.map((item) => <article className="source-result-card" key={item.id}><div className="source-result-top"><div><div className="source-result-title">{item.title}</div><p>{item.publisher || "Publisher not supplied"}{item.publishedAt ? ` · ${item.publishedAt}` : ""}</p></div><span className={`source-origin${item.origin === "user_submitted" ? " user" : ""}`}>{item.origin === "google_factcheck_api" ? "Retrieved result · unverified" : "User-submitted · unverified"}</span></div><p className="source-relation">{EVIDENCE_RELATION_LABELS[item.relation]} · attached to {draft.claims.findIndex((claim) => claim.id === item.claimId) + 1 ? `Claim ${draft.claims.findIndex((claim) => claim.id === item.claimId) + 1}` : "unassigned claim"}</p>{item.excerpt && <p>{item.excerpt}</p>}<div className="source-result-top"><a href={item.url} target="_blank" rel="noopener noreferrer">Open source <ExternalLink size={11} /></a><button className="remove-file" type="button" onClick={() => removeEvidence(item.id)}>Remove</button></div></article>)}</div>
              <div className="workspace-actions"><button className="button button-outline" type="button" onClick={goBack}><ArrowLeft size={15} /> Back</button><div className="workspace-actions-right"><button className="button button-dark" type="button" onClick={() => { saveLocally("Evidence list saved locally."); setStep(3); }}>Prepare report <ArrowRight size={15} /></button></div></div>
            </section>
          )}

          {step === 3 && report && (
            <section aria-labelledby="report-heading">
              <div className="workspace-panel-heading"><div><h2 id="report-heading">Write the report</h2><p>TRACE drafts a structured report from your reviewed claims and cited sources. You control the assessment. No automatic truth score is produced.</p></div><span className="heading-mark"><ShieldCheck size={17} /></span></div>
              <div className="form-field"><label htmlFor="report-summary">Executive summary <span className="form-hint">Investigator-written; put specific conclusions in the claim assessments below.</span></label><textarea id="report-summary" value={draft.executiveSummary} maxLength={2_000} onChange={(event) => updateDraft("executiveSummary", event.target.value)} placeholder="Summarise what was examined, what the sources say and what remains unresolved. Avoid unsupported factual conclusions." /></div>
              <div className="form-field"><label htmlFor="overall-assessment">Overall assessment (your editorial judgment)</label><select id="overall-assessment" value={draft.overallAssessment} onChange={(event) => updateDraft("overallAssessment", event.target.value as Assessment)}>{ASSESSMENT_OPTIONS.map((assessment) => <option value={assessment} key={assessment}>{ASSESSMENT_LABELS[assessment]}</option>)}</select><p className="form-hint">This is a human-selected label. It is not an automated finding or proof of truth.</p></div>
              {draft.overallAssessment !== "not_assessed" && <div className="form-field"><label htmlFor="overall-explanation">Why does this assessment fit?</label><textarea id="overall-explanation" value={draft.overallExplanation} maxLength={1_200} onChange={(event) => updateDraft("overallExplanation", event.target.value)} placeholder="Explain the evidence balance and remaining uncertainty." /><p className="form-hint">Specific factual conclusions need claim-level citations below.</p></div>}
              <div className="claim-editor-list" style={{ marginTop: 24 }}>
                {completeClaims.map((claim, index) => {
                  const count = draft.evidence.filter((item) => item.claimId === claim.id).length;
                  const needsSource = needsCitationForAssessment(claim.assessment);
                  return <article className="claim-editor" key={claim.id}><div className="claim-editor-head"><span>CLAIM {String(index + 1).padStart(2, "0")}</span><span className={`assessment-mini ${assessmentGroups[claim.assessment]}`}>{ASSESSMENT_LABELS[claim.assessment]}</span></div><h3 className="report-claim-title">{claim.text}</h3><div className="form-field"><label htmlFor={`assessment-${claim.id}`}>Assessment</label><select id={`assessment-${claim.id}`} value={claim.assessment} onChange={(event) => setClaimValue(claim.id, "assessment", event.target.value)}>{ASSESSMENT_OPTIONS.map((assessment) => <option value={assessment} key={assessment}>{ASSESSMENT_LABELS[assessment]}</option>)}</select></div><div className="form-field"><label htmlFor={`explanation-${claim.id}`}>Plain-language explanation</label><textarea id={`explanation-${claim.id}`} value={claim.explanation} maxLength={1_200} onChange={(event) => setClaimValue(claim.id, "explanation", event.target.value)} placeholder="Explain which evidence matters, source limitations and what remains unknown." /></div><p className={`form-hint${needsSource && count === 0 && claim.assessment !== "not_assessed" ? " hint-warning" : ""}`}>{claim.assessment === "not_assessed" ? "No assessment selected. This claim remains open." : `${count} citation${count === 1 ? "" : "s"} attached. ${needsSource ? "At least one citation is required for this conclusion." : "This uncertainty label does not assert a factual conclusion."}`}</p></article>;
                })}
              </div>
              {draft.savedInvestigationId && <div className="form-field"><label htmlFor="correction-note">Correction or update note <span className="form-hint">Required when you publish a new version of a saved investigation.</span></label><textarea id="correction-note" value={draft.correctionNote} maxLength={1_000} onChange={(event) => updateDraft("correctionNote", event.target.value)} placeholder="State what changed and why. This note appears in the report's version history." /><p className="form-hint">Keep the note factual and avoid adding private information.</p></div>}
              <div className="form-field" style={{ marginTop: 22 }}><label htmlFor="report-limitations">Additional limitations or unresolved questions (optional)</label><textarea id="report-limitations" value={draft.limitations} maxLength={1_500} onChange={(event) => updateDraft("limitations", event.target.value)} placeholder="What could not be accessed? What evidence would change this assessment?" /></div>
              <div className="input-disclosure"><AlertTriangle size={15} /><div>Before sharing publicly or by unlisted link, remove personal information, allegations without supporting evidence and anything you do not have permission to share. Public reports may be indexed or copied.</div></div>
              <div className="form-field"><span className="form-label">Report privacy</span><div className="visibility-picker">{(["private", "unlisted", "public"] as Visibility[]).map((visibility) => <button type="button" key={visibility} className={`visibility-option${draft.visibility === visibility ? " active" : ""}`} onClick={() => { updateDraft("visibility", visibility); setPublishReviewed(false); }}><strong>{visibility === "private" ? "Private" : visibility === "unlisted" ? "Unlisted link" : "Public"}</strong><span>{visibility === "private" ? "Only you can view it in your account." : visibility === "unlisted" ? "Anyone with the link can view it." : "Anyone can discover and view it."}</span></button>)}</div></div>
              {draft.visibility !== "private" && <><label className="checkbox-row"><input type="checkbox" checked={publishReviewed} onChange={(event) => setPublishReviewed(event.target.checked)} />I reviewed the report content for personal or sensitive information and intentionally approve {draft.visibility === "public" ? "public" : "unlisted-link"} sharing.</label>{draft.sourceUrl && <label className="checkbox-row" style={{ marginTop: 8 }}><input type="checkbox" checked={includeSourceUrl} onChange={(event) => setIncludeSourceUrl(event.target.checked)} />Include the submitted source URL in the shared report. It is omitted by default.</label>}</>}
              <div className="report-preview" style={{ marginTop: 21 }}>
                <div className="report-preview-head"><div><span className="micro-label">TRACE INVESTIGATION REPORT · PREVIEW</span><h3>{draft.title || "Untitled investigation"}</h3></div><StatusPill assessment={draft.overallAssessment} /></div>
                <p className="report-preview-summary">{draft.executiveSummary.trim() || "No executive conclusion supplied. This report records the claims and source material for further review."}</p>
                {completeClaims.map((claim, index) => <article className="report-claim-card" key={claim.id}><div className="report-claim-meta"><span className="claim-index">CLAIM {String(index + 1).padStart(2, "0")}</span><StatusPill assessment={claim.assessment} compact /></div><h4>{claim.text}</h4><p>{claim.explanation || "No explanation supplied yet."}</p>{draft.evidence.filter((item) => item.claimId === claim.id).map((source) => <div className="report-citation" key={source.id}><span>Unverified citation · {EVIDENCE_RELATION_LABELS[source.relation]}</span><a href={source.url} target="_blank" rel="noopener noreferrer">{source.title} <ExternalLink size={10} /></a></div>)}</article>)}
                <div className="report-limitations"><strong>Limitations &amp; provenance</strong><span>No file provenance or C2PA credential inspection was performed. User-added source URLs have not been independently verified. Missing metadata is not evidence of fabrication.</span></div>
              </div>
              {hasReportErrors && <div className="alert-box"><Info size={15} />{assessmentErrors.length ? `${assessmentErrors.length} claim${assessmentErrors.length === 1 ? " needs" : "s need"} an explanation and, for a factual conclusion, a citation.` : "Choose an assessment other than “not assessed” only when your explanation and evidence justify it. An inconclusive report is valid."}</div>}
              {reportLink && <div className="form-field" style={{ marginTop: 17 }}><label htmlFor="share-link">Shareable report URL</label><div className="share-link-row"><input id="share-link" className="inline-form-control" readOnly value={reportLink} /><button className="button button-outline button-small" type="button" onClick={() => void copyReportLink()}><ClipboardCopy size={13} /> Copy</button><Link className="button button-outline button-small" href={reportLink.replace(window.location.origin, "")} target="_blank">Open <ExternalLink size={12} /></Link></div></div>}
              <div className="workspace-actions workspace-actions-wrap"><button className="button button-outline" type="button" onClick={goBack}><ArrowLeft size={15} /> Back to evidence</button><div className="workspace-actions-right"><button className="button button-outline" type="button" onClick={downloadReport}><Download size={14} /> Export JSON</button><button className="button button-outline" type="button" onClick={() => window.print()}><FileText size={14} /> Print / PDF</button><button className="button button-dark" type="button" onClick={() => void saveReportToWorkspace()} disabled={busy}>{busy ? <LoaderCircle className="spin" size={14} /> : supabase && user ? <Cloud size={14} /> : <LockKeyhole size={14} />}{supabase && user ? "Save to workspace" : "Save report"}</button></div></div>
              {(!configured || !user) && <div className="setup-notice"><strong>{!configured ? "Cloud workspace is not configured." : "Sign in to save across devices."}</strong>{!configured ? "The report can be exported or retained in this browser. Cloud auth and sharing require a dedicated TRACE Supabase project; existing shared product databases are intentionally not used." : <><Link href="/login">Sign in</Link> to save reports to your private workspace. No cloud save occurs until you choose it.</>}</div>}
              {authLoading && <p className="form-hint">Checking account status…</p>}
              <div className="workspace-actions" style={{ borderTop: 0, paddingTop: 4 }}><button className="button button-quiet button-small" type="button" onClick={() => { if (window.confirm("Delete this draft from this browser? This does not delete cloud copies.")) { deleteLocalInvestigation(draft.id); startNewInvestigation(); } }}><Trash2 size={13} /> Delete local draft</button><button className="button button-quiet button-small" type="button" onClick={startNewInvestigation}><Plus size={13} /> Start a new investigation</button></div>
            </section>
          )}
        </div>
      </div>

      <div className="workspace-below-note"><span><ShieldCheck size={15} /> Honest status, always</span><p>TRACE distinguishes user statements, retrieved references and its own assessment. A report can stay unverified or inconclusive when evidence is missing or conflicts.</p><Link href="/methodology">Read the methodology <ArrowRight size={14} /></Link></div>
    </div>
  );
}

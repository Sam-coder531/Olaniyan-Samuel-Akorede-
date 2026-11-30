import type { ClaimDraft } from "./types";

/**
 * A deliberately modest, non-AI claim splitter. It keeps the submitter's words
 * and breaks on sentence/line boundaries only; it does not decide what is true
 * or invent facts. Users review and edit every candidate before continuing.
 */
export function extractClaimCandidates(input: string, limit = 8): string[] {
  const normalized = input
    .replace(/\r\n?/g, "\n")
    .replace(/[\u200B-\u200D\uFEFF]/g, "")
    .trim();
  if (!normalized) return [];

  const fragments = normalized
    .split(/\n+|(?<=[.!?])\s+(?=[\p{Lu}\p{N}"“‘])/u)
    .map((fragment) => fragment.replace(/^\s*(?:[-*•]|\d+[.)])\s*/, "").trim())
    .filter((fragment) => fragment.length > 0);

  const seen = new Set<string>();
  const unique: string[] = [];
  for (const fragment of fragments) {
    const key = fragment.toLocaleLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    unique.push(fragment);
    if (unique.length >= Math.max(1, Math.min(limit, 12))) break;
  }
  return unique;
}

export function toClaimDrafts(candidates: string[]): ClaimDraft[] {
  return candidates.map((text) => ({
    id: makeId(),
    text,
    assessment: "not_assessed",
    explanation: "",
  }));
}

export function makeId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `local-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

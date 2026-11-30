import type { Assessment } from "@/lib/trace/types";
import { ASSESSMENT_LABELS } from "@/lib/trace/types";

const tone: Record<Assessment, string> = {
  supported: "tone-supported",
  contradicted: "tone-contradicted",
  partial: "tone-partial",
  misleading: "tone-misleading",
  unverified: "tone-unverified",
  insufficient: "tone-insufficient",
  not_assessed: "tone-not-assessed",
};

export function StatusPill({ assessment, compact = false }: { assessment: Assessment; compact?: boolean }) {
  return (
    <span className={`status-pill ${tone[assessment]}${compact ? " status-pill-compact" : ""}`}>
      <span className="status-indicator" />
      {compact && assessment !== "not_assessed" ? assessment : ASSESSMENT_LABELS[assessment]}
    </span>
  );
}

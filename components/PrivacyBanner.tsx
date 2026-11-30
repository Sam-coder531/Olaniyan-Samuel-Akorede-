"use client";

import React from "react";
import {
  Eye,
  EyeOff,
  Lock,
  Share2,
  FileCheck2,
  ShieldAlert,
} from "lucide-react";

interface PrivacyBannerProps {
  blindMode: boolean;
  onToggleBlindMode: () => void;
  sealedCount: number;
  totalParticipants: number;
  allRevealed: boolean;
  onUnsealAll: () => void;
  onOpenShare: () => void;
  onOpenAccord: () => void;
}

export function PrivacyBanner({
  blindMode,
  onToggleBlindMode,
  sealedCount,
  totalParticipants,
  allRevealed,
  onUnsealAll,
  onOpenShare,
  onOpenAccord,
}: PrivacyBannerProps) {
  return (
    <div
      className="rounded-2xl border px-4 py-3 flex flex-wrap items-center justify-between gap-3 no-print"
      style={{
        backgroundColor: "var(--surface)",
        borderColor: blindMode
          ? "color-mix(in srgb, var(--accent) 45%, transparent)"
          : "var(--border)",
      }}
    >
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={onToggleBlindMode}
          className="inline-flex items-center gap-2 rounded-xl px-3 py-1.5 text-xs font-semibold border transition-all cursor-pointer"
          style={{
            backgroundColor: blindMode
              ? "var(--accent)"
              : "var(--surface-elevated)",
            color: blindMode ? "var(--accent-contrast)" : "var(--text)",
            borderColor: blindMode ? "var(--accent)" : "var(--border-strong)",
          }}
        >
          {blindMode ? (
            <>
              <EyeOff className="w-3.5 h-3.5" />
              Blind Curtain: ON
            </>
          ) : (
            <>
              <Eye className="w-3.5 h-3.5" />
              Blind Curtain: OFF
            </>
          )}
        </button>

        <p
          className="text-xs leading-snug hidden md:block"
          style={{ color: "var(--text-muted)" }}
        >
          {blindMode ? (
            allRevealed ? (
              <span style={{ color: "var(--emerald)" }}>
                All {totalParticipants} cryptographic seals verified &amp; unsealed.
              </span>
            ) : (
              <span>
                Pass-the-device privacy active ({sealedCount}/{totalParticipants}{" "}
                sealed with SHA-256). No one can peek before final reveal.
              </span>
            )
          ) : (
            <span>
              Open sandbox mode — 100% client-side, zero servers. Enable Blind
              Curtain for private pass-the-device negotiations.
            </span>
          )}
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {blindMode && !allRevealed && sealedCount === totalParticipants && totalParticipants > 0 && (
          <button
            type="button"
            onClick={onUnsealAll}
            className="inline-flex items-center gap-1.5 rounded-xl px-3.5 py-1.5 text-xs font-semibold cursor-pointer transition-transform active:scale-95"
            style={{
              backgroundColor: "var(--emerald)",
              color: "#06140e",
            }}
          >
            <Lock className="w-3.5 h-3.5" />
            Unseal &amp; Resolve Now
          </button>
        )}

        {blindMode && !allRevealed && sealedCount < totalParticipants && (
          <span
            className="inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium border"
            style={{
              backgroundColor: "var(--accent-soft)",
              borderColor: "color-mix(in srgb, var(--accent) 30%, transparent)",
              color: "var(--accent)",
            }}
          >
            <ShieldAlert className="w-3.5 h-3.5" />
            {totalParticipants - sealedCount} left to seal
          </span>
        )}

        <button
          type="button"
          onClick={onOpenShare}
          className="inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium border transition-colors cursor-pointer hover:opacity-90"
          style={{
            backgroundColor: "var(--surface-elevated)",
            borderColor: "var(--border-strong)",
            color: "var(--text)",
          }}
        >
          <Share2 className="w-3.5 h-3.5" style={{ color: "var(--accent)" }} />
          Encrypted Link
        </button>

        <button
          type="button"
          onClick={onOpenAccord}
          className="inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold transition-opacity cursor-pointer hover:opacity-90"
          style={{
            backgroundColor: "var(--accent)",
            color: "var(--accent-contrast)",
          }}
        >
          <FileCheck2 className="w-3.5 h-3.5" />
          Mint Accord
        </button>
      </div>
    </div>
  );
}

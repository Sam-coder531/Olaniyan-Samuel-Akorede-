"use client";

import React from "react";
import { CheckCircle2, AlertTriangle } from "lucide-react";
import { TheoremStatus } from "@/lib/engines/types";

export function TheoremBadges({ theorems }: { theorems: TheoremStatus[] }) {
  if (!theorems.length) return null;

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
      {theorems.map((t) => (
        <div
          key={t.id}
          className="rounded-xl border px-3.5 py-2.5 transition-colors"
          style={{
            backgroundColor: t.passed ? "var(--emerald-soft)" : "var(--rose-soft)",
            borderColor: t.passed
              ? "color-mix(in srgb, var(--emerald) 35%, transparent)"
              : "color-mix(in srgb, var(--rose) 35%, transparent)",
          }}
        >
          <div className="flex items-center gap-2">
            {t.passed ? (
              <CheckCircle2
                className="w-4 h-4 shrink-0"
                style={{ color: "var(--emerald)" }}
              />
            ) : (
              <AlertTriangle
                className="w-4 h-4 shrink-0"
                style={{ color: "var(--rose)" }}
              />
            )}
            <span className="text-xs font-semibold uppercase tracking-wider">
              {t.label}
            </span>
          </div>
          <p
            className="mt-1 text-xs leading-relaxed"
            style={{ color: "var(--text-muted)" }}
          >
            {t.detail}
          </p>
        </div>
      ))}
    </div>
  );
}

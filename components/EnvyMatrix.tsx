"use client";

import React from "react";
import { ShieldCheck } from "lucide-react";
import { EnvyMatrixData } from "@/lib/engines/types";

function formatCell(
  val: number,
  unit: EnvyMatrixData["unit"],
  currency?: string
): string {
  if (unit === "percent") return `${val.toFixed(1)}%`;
  if (unit === "currency") {
    const sign = val < -0.005 ? "-" : "";
    const abs = Math.abs(val);
    const formatted =
      abs >= 1000
        ? Math.round(abs).toLocaleString("en-US")
        : abs.toFixed(0);
    return `${sign}${currency || "$"}${formatted}`;
  }
  return val.toFixed(1);
}

export function EnvyMatrix({ data }: { data: EnvyMatrixData }) {
  const n = data.participants.length;
  if (n === 0 || data.matrix.length === 0) return null;

  const isLowerBetter = data.mode === "lower-is-better";

  return (
    <div
      className="rounded-2xl border p-4 sm:p-5"
      style={{
        backgroundColor: "var(--surface)",
        borderColor: "var(--border)",
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div className="flex items-center gap-2">
          <ShieldCheck
            className="w-4 h-4"
            style={{ color: "var(--emerald)" }}
          />
          <h3 className="text-sm font-semibold tracking-tight">
            Interactive Envy-Free Mathematical Proof Matrix
          </h3>
        </div>
        <span
          className="text-xs"
          style={{ color: "var(--text-muted)" }}
        >
          Row = Evaluator · Column = Bundle Received (
          {isLowerBetter ? "lower dread wins" : "higher value wins"})
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-xs border-collapse">
          <thead>
            <tr>
              <th
                className="text-left py-2 px-3 font-medium border-b"
                style={{
                  color: "var(--text-muted)",
                  borderColor: "var(--border)",
                }}
              >
                Evaluator \ Outcome
              </th>
              {data.participants.map((p, k) => (
                <th
                  key={`col-${k}`}
                  className="text-right py-2 px-3 font-medium border-b"
                  style={{
                    color: "var(--text-muted)",
                    borderColor: "var(--border)",
                  }}
                >
                  {p}&apos;s Share
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.participants.map((p, i) => {
              const ownVal = data.matrix[i]?.[i] ?? 0;
              return (
                <tr key={`row-${i}`}>
                  <td
                    className="py-2.5 px-3 font-medium border-b"
                    style={{ borderColor: "var(--border)" }}
                  >
                    {p}
                  </td>
                  {data.participants.map((target, k) => {
                    const val = data.matrix[i]?.[k] ?? 0;
                    const isOwn = i === k;
                    const isEnvied =
                      !isOwn &&
                      (isLowerBetter
                        ? val < ownVal - 0.05
                        : val > ownVal + 0.05);

                    return (
                      <td
                        key={`cell-${i}-${k}`}
                        className="py-2.5 px-3 text-right font-mono-num border-b"
                        title={
                          isOwn
                            ? `${p}'s own assigned outcome`
                            : isEnvied
                              ? `${p} would prefer ${target}'s bundle`
                              : `${p} prefers their own outcome over ${target}'s`
                        }
                        style={{
                          borderColor: "var(--border)",
                          backgroundColor: isOwn
                            ? "var(--emerald-soft)"
                            : isEnvied
                              ? "var(--rose-soft)"
                              : "transparent",
                          color: isOwn
                            ? "var(--emerald)"
                            : isEnvied
                              ? "var(--rose)"
                              : "var(--text-muted)",
                          fontWeight: isOwn ? 700 : 400,
                        }}
                      >
                        {formatCell(val, data.unit, data.currencySymbol)}
                        {isOwn && (
                          <span className="ml-1.5 text-[10px] uppercase tracking-wider opacity-80">
                            OWN
                          </span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p
        className="mt-3 text-xs leading-relaxed"
        style={{ color: "var(--text-muted)" }}
      >
        How to read this proof: Highlighted green diagonal cells show each
        person&apos;s evaluation of their own outcome. When no off-diagonal cell
        beats the green diagonal in its row, the agreement is{" "}
        <strong style={{ color: "var(--text)" }}>
          mathematically envy-free
        </strong>
        .
      </p>
    </div>
  );
}

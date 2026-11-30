"use client";

import React, { useEffect, useState } from "react";
import {
  X,
  CheckCircle2,
  AlertTriangle,
  Copy,
  Check,
  Download,
  Printer,
  ShieldCheck,
  FileSearch,
} from "lucide-react";
import {
  AccordCertificate,
  verifyAccordCertificate,
} from "@/lib/crypto/accord";
import { EquinoxOrrery } from "./EquinoxOrrery";

interface AccordModalProps {
  open: boolean;
  onClose: () => void;
  certificate: AccordCertificate | null;
}

export function AccordModal({ open, onClose, certificate }: AccordModalProps) {
  const [tab, setTab] = useState<"certificate" | "verify">("certificate");
  const [copied, setCopied] = useState<"none" | "md" | "json">("none");
  const [verifyInput, setVerifyInput] = useState("");
  const [verifyResult, setVerifyResult] = useState<{
    valid: boolean;
    reason: string;
    certificate?: AccordCertificate;
  } | null>(null);

  useEffect(() => {
    if (open) {
      setTab("certificate");
      setCopied("none");
    }
  }, [open]);

  if (!open) return null;

  const buildMarkdown = (cert: AccordCertificate) => {
    const lines = [
      `# EQUINOX Mathematical Accord — ${cert.title}`,
      ``,
      `- **Issued (UTC):** ${cert.issuedAt}`,
      `- **Engine:** ${cert.engine}`,
      `- **Participants:** ${cert.participants.join(", ")}`,
      `- **SHA-256 Fingerprint:** \`${cert.digest}\``,
      ``,
      `## Agreed Resolution`,
      ...cert.summaryLines.map((l) => `- ${l}`),
      ``,
      `## Verified Mathematical Guarantees`,
      ...cert.theorems.map(
        (t) => `- [${t.passed ? "x" : " "}] **${t.label}:** ${t.detail}`
      ),
      ``,
      `_Computed 100% locally via EQUINOX — The Universal Fairness Engine._`,
    ];
    return lines.join("\n");
  };

  const handleCopy = async (kind: "md" | "json") => {
    if (!certificate) return;
    const text =
      kind === "md"
        ? buildMarkdown(certificate)
        : JSON.stringify(certificate, null, 2);
    await navigator.clipboard.writeText(text);
    setCopied(kind);
    setTimeout(() => setCopied("none"), 2200);
  };

  const handleDownloadJson = () => {
    if (!certificate) return;
    const blob = new Blob([JSON.stringify(certificate, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `equinox-accord-${certificate.engine}-${certificate.issuedAt.slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleVerify = async () => {
    const res = await verifyAccordCertificate(verifyInput);
    setVerifyResult(res);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 overflow-y-auto"
      style={{ backgroundColor: "rgba(4, 6, 10, 0.78)", backdropFilter: "blur(8px)" }}
    >
      <div
        className="w-full max-w-2xl rounded-3xl border shadow-2xl overflow-hidden print-only-container"
        style={{
          backgroundColor: "var(--surface)",
          borderColor: "var(--border-strong)",
        }}
      >
        {/* Top bar */}
        <div
          className="flex items-center justify-between px-6 py-4 border-b no-print"
          style={{ borderColor: "var(--border)" }}
        >
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setTab("certificate")}
              className="px-3.5 py-1.5 rounded-xl text-xs font-semibold cursor-pointer transition-colors"
              style={{
                backgroundColor:
                  tab === "certificate" ? "var(--accent)" : "transparent",
                color:
                  tab === "certificate"
                    ? "var(--accent-contrast)"
                    : "var(--text-muted)",
              }}
            >
              <span className="inline-flex items-center gap-1.5">
                <ShieldCheck className="w-3.5 h-3.5" />
                Minted Accord
              </span>
            </button>
            <button
              type="button"
              onClick={() => setTab("verify")}
              className="px-3.5 py-1.5 rounded-xl text-xs font-semibold cursor-pointer transition-colors"
              style={{
                backgroundColor:
                  tab === "verify" ? "var(--accent)" : "transparent",
                color:
                  tab === "verify"
                    ? "var(--accent-contrast)"
                    : "var(--text-muted)",
              }}
            >
              <span className="inline-flex items-center gap-1.5">
                <FileSearch className="w-3.5 h-3.5" />
                Verify Proof JSON
              </span>
            </button>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="p-1.5 rounded-lg cursor-pointer hover:opacity-80"
            style={{ color: "var(--text-muted)" }}
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {tab === "certificate" && certificate && (
          <div className="p-6 sm:p-8 space-y-5">
            <div className="flex items-start justify-between gap-4">
              <div>
                <p
                  className="text-[11px] font-semibold uppercase tracking-[0.2em]"
                  style={{ color: "var(--accent)" }}
                >
                  EQUINOX · Cryptographic Fairness Accord
                </p>
                <h2 className="font-display text-2xl sm:text-3xl font-semibold mt-1">
                  {certificate.title}
                </h2>
                <p
                  className="text-xs mt-1 font-mono-num"
                  style={{ color: "var(--text-muted)" }}
                >
                  Issued {new Date(certificate.issuedAt).toUTCString()} ·{" "}
                  {certificate.participants.join(" · ")}
                </p>
              </div>
              <EquinoxOrrery balanced size={48} />
            </div>

            {/* Summary lines */}
            <div
              className="rounded-2xl border p-4 space-y-2"
              style={{
                backgroundColor: "var(--surface-elevated)",
                borderColor: "var(--border)",
              }}
            >
              <div
                className="text-[11px] font-semibold uppercase tracking-wider"
                style={{ color: "var(--text-muted)" }}
              >
                Binding Mathematical Resolution
              </div>
              <ul className="space-y-1.5 text-sm">
                {certificate.summaryLines.map((line, i) => (
                  <li key={i} className="flex items-start gap-2">
                    <span style={{ color: "var(--accent)" }}>•</span>
                    <span className="font-mono-num">{line}</span>
                  </li>
                ))}
              </ul>
            </div>

            {/* Verified guarantees */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {certificate.theorems.map((t, idx) => (
                <div
                  key={idx}
                  className="rounded-xl border px-3 py-2 text-xs"
                  style={{
                    borderColor: "var(--border)",
                    backgroundColor: t.passed
                      ? "var(--emerald-soft)"
                      : "var(--rose-soft)",
                  }}
                >
                  <div className="font-semibold flex items-center gap-1.5">
                    {t.passed ? (
                      <CheckCircle2
                        className="w-3.5 h-3.5"
                        style={{ color: "var(--emerald)" }}
                      />
                    ) : (
                      <AlertTriangle
                        className="w-3.5 h-3.5"
                        style={{ color: "var(--rose)" }}
                      />
                    )}
                    {t.label}
                  </div>
                  <p
                    className="mt-0.5 text-[11px]"
                    style={{ color: "var(--text-muted)" }}
                  >
                    {t.detail}
                  </p>
                </div>
              ))}
            </div>

            {/* SHA-256 Digest */}
            <div
              className="rounded-xl border px-4 py-3"
              style={{
                backgroundColor: "var(--bg)",
                borderColor: "var(--border)",
              }}
            >
              <div
                className="text-[10px] font-semibold uppercase tracking-widest"
                style={{ color: "var(--text-muted)" }}
              >
                Tamper-Evident SHA-256 Accord Fingerprint
              </div>
              <div
                className="mt-1 font-mono-num text-xs break-all select-all"
                style={{ color: "var(--emerald)" }}
              >
                {certificate.digest}
              </div>
            </div>

            {/* Actions */}
            <div className="flex flex-wrap items-center gap-2 pt-1 no-print">
              <button
                type="button"
                onClick={() => window.print()}
                className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-semibold cursor-pointer"
                style={{
                  backgroundColor: "var(--accent)",
                  color: "var(--accent-contrast)",
                }}
              >
                <Printer className="w-3.5 h-3.5" />
                Print / Save PDF
              </button>
              <button
                type="button"
                onClick={handleDownloadJson}
                className="inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-medium border cursor-pointer"
                style={{
                  backgroundColor: "var(--surface-elevated)",
                  borderColor: "var(--border-strong)",
                }}
              >
                <Download className="w-3.5 h-3.5" />
                Download Proof JSON
              </button>
              <button
                type="button"
                onClick={() => handleCopy("md")}
                className="inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-medium border cursor-pointer"
                style={{
                  backgroundColor: "var(--surface-elevated)",
                  borderColor: "var(--border-strong)",
                }}
              >
                {copied === "md" ? (
                  <Check className="w-3.5 h-3.5" style={{ color: "var(--emerald)" }} />
                ) : (
                  <Copy className="w-3.5 h-3.5" />
                )}
                {copied === "md" ? "Copied Summary" : "Copy Markdown"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setVerifyInput(JSON.stringify(certificate, null, 2));
                  setTab("verify");
                }}
                className="inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-medium border cursor-pointer"
                style={{
                  backgroundColor: "transparent",
                  borderColor: "var(--border)",
                  color: "var(--text-muted)",
                }}
              >
                Test Verifier →
              </button>
            </div>
          </div>
        )}

        {tab === "verify" && (
          <div className="p-6 sm:p-8 space-y-4">
            <div>
              <h3 className="font-display text-xl font-semibold">
                Independent SHA-256 Accord Verifier
              </h3>
              <p
                className="text-xs mt-1 leading-relaxed"
                style={{ color: "var(--text-muted)" }}
              >
                Paste any exported EQUINOX Accord JSON below to mathematically
                confirm that not a single dollar, percentage, name, or item was
                altered after minting. Try changing one digit to watch tamper
                detection catch it immediately.
              </p>
            </div>

            <textarea
              value={verifyInput}
              onChange={(e) => {
                setVerifyInput(e.target.value);
                setVerifyResult(null);
              }}
              rows={8}
              placeholder='Paste exported {"protocol": "EQUINOX-ACCORD-V1", ...} JSON here'
              className="w-full rounded-xl border p-3 font-mono-num text-xs focus:outline-none"
              style={{
                backgroundColor: "var(--bg)",
                borderColor: "var(--border-strong)",
                color: "var(--text)",
              }}
            />

            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={handleVerify}
                className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-semibold cursor-pointer"
                style={{
                  backgroundColor: "var(--accent)",
                  color: "var(--accent-contrast)",
                }}
              >
                <ShieldCheck className="w-3.5 h-3.5" />
                Verify Cryptographic Integrity
              </button>
            </div>

            {verifyResult && (
              <div
                className="rounded-xl border p-4 flex items-start gap-3"
                style={{
                  backgroundColor: verifyResult.valid
                    ? "var(--emerald-soft)"
                    : "var(--rose-soft)",
                  borderColor: verifyResult.valid
                    ? "color-mix(in srgb, var(--emerald) 40%, transparent)"
                    : "color-mix(in srgb, var(--rose) 40%, transparent)",
                }}
              >
                {verifyResult.valid ? (
                  <CheckCircle2
                    className="w-5 h-5 shrink-0 mt-0.5"
                    style={{ color: "var(--emerald)" }}
                  />
                ) : (
                  <AlertTriangle
                    className="w-5 h-5 shrink-0 mt-0.5"
                    style={{ color: "var(--rose)" }}
                  />
                )}
                <div className="text-xs space-y-1">
                  <div className="font-semibold text-sm">
                    {verifyResult.valid
                      ? "Authentic & Unmodified Accord"
                      : "Verification Failed — Tampering or Invalid Format"}
                  </div>
                  <p style={{ color: "var(--text-muted)" }}>
                    {verifyResult.reason}
                  </p>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

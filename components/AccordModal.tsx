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
  Globe2,
  CloudUpload,
  Loader2,
  Search,
} from "lucide-react";
import {
  AccordCertificate,
  verifyAccordCertificate,
} from "@/lib/crypto/accord";
import {
  EquinoxAccordRecord,
  fetchRegistryFeed,
  lookupAccordInRegistry,
  publishAccordToRegistry,
} from "@/lib/supabase/client";
import { EquinoxOrrery } from "./EquinoxOrrery";

interface AccordModalProps {
  open: boolean;
  initialTab?: "certificate" | "verify" | "registry";
  initialLookupCode?: string;
  onClose: () => void;
  certificate: AccordCertificate | null;
  onPublished?: () => void;
}

export function AccordModal({
  open,
  initialTab = "certificate",
  initialLookupCode,
  onClose,
  certificate,
  onPublished,
}: AccordModalProps) {
  const [tab, setTab] = useState<"certificate" | "verify" | "registry">(initialTab);
  const [copied, setCopied] = useState<"none" | "md" | "json" | "link">("none");
  const [verifyInput, setVerifyInput] = useState("");
  const [verifyResult, setVerifyResult] = useState<{
    valid: boolean;
    reason: string;
    certificate?: AccordCertificate;
  } | null>(null);

  // Supabase Registry state
  const [publishing, setPublishing] = useState(false);
  const [publishedRecord, setPublishedRecord] = useState<EquinoxAccordRecord | null>(null);
  const [publishError, setPublishError] = useState<string | null>(null);

  const [lookupQuery, setLookupQuery] = useState("");
  const [lookupBusy, setLookupBusy] = useState(false);
  const [lookupResult, setLookupResult] = useState<{
    record: EquinoxAccordRecord | null;
    cryptoValid: boolean;
    reason: string;
  } | null>(null);
  const [recentFeed, setRecentFeed] = useState<EquinoxAccordRecord[]>([]);
  const [totalRegistryCount, setTotalRegistryCount] = useState<number>(0);

  useEffect(() => {
    if (open) {
      setTab(initialTab);
      setCopied("none");
      setPublishedRecord(null);
      setPublishError(null);
      if (initialLookupCode) {
        setLookupQuery(initialLookupCode);
        setTab("registry");
        handleLookup(initialLookupCode);
      }
      fetchRegistryFeed(6)
        .then(({ totalCount, recent }) => {
          setTotalRegistryCount(totalCount);
          setRecentFeed(recent);
        })
        .catch(() => {});
    }
  }, [open, initialTab, initialLookupCode]);

  const handleLookup = async (override?: string) => {
    const q = (override ?? lookupQuery).trim();
    if (!q) return;
    setLookupBusy(true);
    try {
      const res = await lookupAccordInRegistry(q);
      setLookupResult(res);
    } catch (err) {
      setLookupResult({
        record: null,
        cryptoValid: false,
        reason: err instanceof Error ? err.message : "Lookup failed.",
      });
    } finally {
      setLookupBusy(false);
    }
  };

  if (!open) return null;

  const buildMarkdown = (cert: AccordCertificate) => {
    const lines = [
      `# EQUINOX Mathematical Accord — ${cert.title}`,
      ``,
      `- **Issued (UTC):** ${cert.issuedAt}`,
      `- **Engine:** ${cert.engine}`,
      `- **Participants:** ${cert.participants.join(", ")}`,
      `- **SHA-256 Fingerprint:** \`${cert.digest}\``,
      ...(publishedRecord
        ? [`- **Public Registry Code:** \`${publishedRecord.short_code}\``]
        : []),
      ``,
      `## Agreed Resolution`,
      ...cert.summaryLines.map((l) => `- ${l}`),
      ``,
      `## Verified Mathematical Guarantees`,
      ...cert.theorems.map(
        (t) => `- [${t.passed ? "x" : " "}] **${t.label}:** ${t.detail}`
      ),
      ``,
      `_Computed via EQUINOX — The Universal Mathematical Fairness Engine._`,
    ];
    return lines.join("\n");
  };

  const handleCopy = async (kind: "md" | "json" | "link") => {
    if (kind === "link" && publishedRecord) {
      const url = `${window.location.origin}${window.location.pathname}?accord=${publishedRecord.short_code}`;
      await navigator.clipboard.writeText(url);
      setCopied("link");
      setTimeout(() => setCopied("none"), 2200);
      return;
    }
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

  const handlePublishToSupabase = async () => {
    if (!certificate) return;
    setPublishing(true);
    setPublishError(null);
    try {
      const rec = await publishAccordToRegistry(certificate);
      setPublishedRecord(rec);
      const feed = await fetchRegistryFeed(6);
      setTotalRegistryCount(feed.totalCount);
      setRecentFeed(feed.recent);
      onPublished?.();
    } catch (err) {
      setPublishError(
        err instanceof Error ? err.message : "Failed to publish to Supabase."
      );
    } finally {
      setPublishing(false);
    }
  };

  const handleVerify = async () => {
    const res = await verifyAccordCertificate(verifyInput);
    setVerifyResult(res);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 overflow-y-auto"
      style={{
        backgroundColor: "rgba(4, 6, 10, 0.78)",
        backdropFilter: "blur(8px)",
      }}
    >
      <div
        className="w-full max-w-2xl rounded-3xl border shadow-2xl overflow-hidden my-6 print-only-container"
        style={{
          backgroundColor: "var(--surface)",
          borderColor: "var(--border-strong)",
        }}
      >
        {/* Top bar */}
        <div
          className="flex flex-wrap items-center justify-between gap-2 px-6 py-4 border-b no-print"
          style={{ borderColor: "var(--border)" }}
        >
          <div className="flex flex-wrap items-center gap-1.5">
            {certificate && (
              <button
                type="button"
                onClick={() => setTab("certificate")}
                className="px-3 py-1.5 rounded-xl text-xs font-semibold cursor-pointer transition-colors"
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
            )}
            <button
              type="button"
              onClick={() => setTab("registry")}
              className="px-3 py-1.5 rounded-xl text-xs font-semibold cursor-pointer transition-colors"
              style={{
                backgroundColor:
                  tab === "registry" ? "var(--accent)" : "transparent",
                color:
                  tab === "registry"
                    ? "var(--accent-contrast)"
                    : "var(--text-muted)",
              }}
            >
              <span className="inline-flex items-center gap-1.5">
                <Globe2 className="w-3.5 h-3.5" />
                Supabase Registry ({totalRegistryCount})
              </span>
            </button>
            <button
              type="button"
              onClick={() => setTab("verify")}
              className="px-3 py-1.5 rounded-xl text-xs font-semibold cursor-pointer transition-colors"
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
                Verify JSON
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

        {/* TAB 1: Minted Certificate */}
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

            {/* Supabase Anchor Banner */}
            {publishedRecord && (
              <div
                className="rounded-xl border p-3.5 flex flex-wrap items-center justify-between gap-2 text-xs"
                style={{
                  backgroundColor: "var(--emerald-soft)",
                  borderColor:
                    "color-mix(in srgb, var(--emerald) 40%, transparent)",
                }}
              >
                <div className="space-y-0.5">
                  <div
                    className="font-semibold flex items-center gap-1.5"
                    style={{ color: "var(--emerald)" }}
                  >
                    <Globe2 className="w-4 h-4" />
                    Anchored Permanently in Supabase Registry
                  </div>
                  <div className="font-mono-num">
                    Public Registry ID:{" "}
                    <strong>{publishedRecord.short_code}</strong>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => handleCopy("link")}
                  className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold cursor-pointer no-print"
                  style={{
                    backgroundColor: "var(--emerald)",
                    color: "#06140e",
                  }}
                >
                  {copied === "link" ? (
                    <Check className="w-3.5 h-3.5" />
                  ) : (
                    <Copy className="w-3.5 h-3.5" />
                  )}
                  {copied === "link" ? "Proof Link Copied!" : "Copy Proof URL"}
                </button>
              </div>
            )}

            {publishError && (
              <p className="text-xs" style={{ color: "var(--rose)" }}>
                {publishError}
              </p>
            )}

            {/* Actions */}
            <div className="flex flex-wrap items-center gap-2 pt-1 no-print">
              {!publishedRecord && (
                <button
                  type="button"
                  onClick={handlePublishToSupabase}
                  disabled={publishing}
                  className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-semibold cursor-pointer disabled:opacity-60"
                  style={{
                    backgroundColor: "var(--emerald)",
                    color: "#06140e",
                  }}
                >
                  {publishing ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <CloudUpload className="w-3.5 h-3.5" />
                  )}
                  {publishing
                    ? "Anchoring to Supabase..."
                    : "Anchor to Supabase Registry"}
                </button>
              )}

              <button
                type="button"
                onClick={() => window.print()}
                className="inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold cursor-pointer"
                style={{
                  backgroundColor: "var(--accent)",
                  color: "var(--accent-contrast)",
                }}
              >
                <Printer className="w-3.5 h-3.5" />
                Print / PDF
              </button>

              <button
                type="button"
                onClick={handleDownloadJson}
                className="inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-medium border cursor-pointer"
                style={{
                  backgroundColor: "var(--surface-elevated)",
                  borderColor: "var(--border-strong)",
                }}
              >
                <Download className="w-3.5 h-3.5" />
                JSON
              </button>

              <button
                type="button"
                onClick={() => handleCopy("md")}
                className="inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-medium border cursor-pointer"
                style={{
                  backgroundColor: "var(--surface-elevated)",
                  borderColor: "var(--border-strong)",
                }}
              >
                {copied === "md" ? (
                  <Check
                    className="w-3.5 h-3.5"
                    style={{ color: "var(--emerald)" }}
                  />
                ) : (
                  <Copy className="w-3.5 h-3.5" />
                )}
                {copied === "md" ? "Copied" : "Markdown"}
              </button>
            </div>
          </div>
        )}

        {/* TAB 2: Supabase Public Immutable Accord Registry */}
        {tab === "registry" && (
          <div className="p-6 sm:p-8 space-y-5">
            <div>
              <h3 className="font-display text-xl font-semibold">
                Supabase Immutable Accord Registry
              </h3>
              <p
                className="text-xs mt-1 leading-relaxed"
                style={{ color: "var(--text-muted)" }}
              >
                Look up any published EQUINOX Accord by its Registry ID (
                <code className="font-mono-num">ACC-XXXXXX</code>) or full
                SHA-256 fingerprint. Every record is re-verified locally in your
                browser against its canonical SHA-256 hash.
              </p>
            </div>

            <div className="flex items-center gap-2">
              <input
                type="text"
                value={lookupQuery}
                onChange={(e) => setLookupQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") handleLookup();
                }}
                placeholder="Enter ACC-XXXXXX or eqx-sha256:..."
                className="flex-1 rounded-xl border px-3.5 py-2.5 text-xs font-mono-num focus:outline-none"
                style={{
                  backgroundColor: "var(--bg)",
                  borderColor: "var(--border-strong)",
                  color: "var(--text)",
                }}
              />
              <button
                type="button"
                onClick={() => handleLookup()}
                disabled={lookupBusy}
                className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2.5 text-xs font-semibold cursor-pointer"
                style={{
                  backgroundColor: "var(--accent)",
                  color: "var(--accent-contrast)",
                }}
              >
                {lookupBusy ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Search className="w-3.5 h-3.5" />
                )}
                Verify
              </button>
            </div>

            {lookupResult && (
              <div
                className="rounded-2xl border p-4 space-y-3"
                style={{
                  backgroundColor:
                    lookupResult.record && lookupResult.cryptoValid
                      ? "var(--emerald-soft)"
                      : "var(--rose-soft)",
                  borderColor:
                    lookupResult.record && lookupResult.cryptoValid
                      ? "color-mix(in srgb, var(--emerald) 40%, transparent)"
                      : "color-mix(in srgb, var(--rose) 40%, transparent)",
                }}
              >
                <div className="flex items-start gap-2.5">
                  {lookupResult.record && lookupResult.cryptoValid ? (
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
                  <div className="space-y-1 text-xs min-w-0">
                    <div className="font-semibold text-sm">
                      {lookupResult.record
                        ? `${lookupResult.record.short_code} — ${lookupResult.record.title}`
                        : "Accord Not Found"}
                    </div>
                    <p style={{ color: "var(--text-muted)" }}>
                      {lookupResult.reason}
                    </p>
                  </div>
                </div>

                {lookupResult.record && (
                  <div
                    className="rounded-xl border p-3 space-y-1.5 text-xs"
                    style={{
                      backgroundColor: "var(--surface)",
                      borderColor: "var(--border)",
                    }}
                  >
                    <div className="font-mono-num text-[11px]" style={{ color: "var(--text-muted)" }}>
                      Anchored {new Date(lookupResult.record.created_at).toUTCString()} ·{" "}
                      {lookupResult.record.participants.join(", ")}
                    </div>
                    <ul className="space-y-1">
                      {lookupResult.record.summary_lines.map((l, idx) => (
                        <li key={idx} className="font-mono-num">
                          • {l}
                        </li>
                      ))}
                    </ul>
                    <div
                      className="pt-1.5 font-mono-num text-[10px] break-all"
                      style={{ color: "var(--emerald)" }}
                    >
                      {lookupResult.record.digest}
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* Recent anchored accords */}
            <div className="space-y-2.5 pt-1">
              <div
                className="text-[11px] font-semibold uppercase tracking-wider"
                style={{ color: "var(--text-muted)" }}
              >
                Recent Publicly Anchored Accords ({totalRegistryCount} total)
              </div>
              {recentFeed.length === 0 ? (
                <div
                  className="rounded-xl border p-4 text-xs text-center"
                  style={{
                    backgroundColor: "var(--bg)",
                    borderColor: "var(--border)",
                    color: "var(--text-muted)",
                  }}
                >
                  No Accords anchored yet — mint one and click{" "}
                  <strong>Anchor to Supabase Registry</strong> to become the
                  first permanent public proof!
                </div>
              ) : (
                <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
                  {recentFeed.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        setLookupQuery(item.short_code);
                        handleLookup(item.short_code);
                      }}
                      className="w-full text-left rounded-xl border p-3 flex items-center justify-between gap-3 cursor-pointer hover:opacity-90"
                      style={{
                        backgroundColor: "var(--surface-elevated)",
                        borderColor: "var(--border)",
                      }}
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span
                            className="font-mono-num text-[11px] font-bold px-1.5 py-0.5 rounded"
                            style={{
                              backgroundColor: "var(--accent-soft)",
                              color: "var(--accent)",
                            }}
                          >
                            {item.short_code}
                          </span>
                          <span className="text-xs font-semibold truncate">
                            {item.title}
                          </span>
                        </div>
                        <div
                          className="text-[11px] mt-0.5 truncate"
                          style={{ color: "var(--text-muted)" }}
                        >
                          {item.participants.join(" · ")} ·{" "}
                          {new Date(item.created_at).toLocaleDateString()}
                        </div>
                      </div>
                      <CheckCircle2
                        className="w-4 h-4 shrink-0"
                        style={{ color: "var(--emerald)" }}
                      />
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {/* TAB 3: Offline JSON Verifier */}
        {tab === "verify" && (
          <div className="p-6 sm:p-8 space-y-4">
            <div>
              <h3 className="font-display text-xl font-semibold">
                Offline SHA-256 Accord Verifier
              </h3>
              <p
                className="text-xs mt-1 leading-relaxed"
                style={{ color: "var(--text-muted)" }}
              >
                Paste any exported EQUINOX Accord JSON below to mathematically
                confirm that not a single dollar, percentage, name, or item was
                altered after minting.
              </p>
            </div>

            <textarea
              value={verifyInput}
              onChange={(e) => {
                setVerifyInput(e.target.value);
                setVerifyResult(null);
              }}
              rows={7}
              placeholder='Paste exported {"protocol": "EQUINOX-ACCORD-V1", ...} JSON here'
              className="w-full rounded-xl border p-3 font-mono-num text-xs focus:outline-none"
              style={{
                backgroundColor: "var(--bg)",
                borderColor: "var(--border-strong)",
                color: "var(--text)",
              }}
            />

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

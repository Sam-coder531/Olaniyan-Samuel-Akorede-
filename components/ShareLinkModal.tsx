"use client";

import React, { useEffect, useState } from "react";
import { X, Lock, Copy, Check, Link2, Sparkles, Unlock } from "lucide-react";
import {
  encodeStateToHash,
  SharedStateEnvelope,
} from "@/lib/crypto/accord";

interface ShareLinkModalProps {
  open: boolean;
  onClose: () => void;
  envelope: SharedStateEnvelope;
}

export function ShareLinkModal({
  open,
  onClose,
  envelope,
}: ShareLinkModalProps) {
  const [passphrase, setPassphrase] = useState("");
  const [generatedUrl, setGeneratedUrl] = useState("");
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setBusy(true);
    encodeStateToHash(envelope, passphrase)
      .then((hash) => {
        if (cancelled) return;
        const base =
          typeof window !== "undefined"
            ? `${window.location.origin}${window.location.pathname}`
            : "";
        setGeneratedUrl(`${base}${hash}`);
        setBusy(false);
      })
      .catch(() => setBusy(false));
    return () => {
      cancelled = true;
    };
  }, [open, envelope, passphrase]);

  if (!open) return null;

  const generateRandomKey = () => {
    const words = [
      "orbit",
      "solstice",
      "equinox",
      "prism",
      "cedar",
      "harbor",
      "zenith",
      "amber",
      "meridian",
      "atlas",
      "cobalt",
      "linen",
    ];
    const bytes = crypto.getRandomValues(new Uint8Array(3));
    const phrase = Array.from(bytes)
      .map((b) => words[b % words.length])
      .join("-");
    setPassphrase(`${phrase}-${10 + (bytes[0] % 89)}`);
  };

  const handleCopy = async () => {
    if (!generatedUrl) return;
    await navigator.clipboard.writeText(generatedUrl);
    setCopied(true);
    setTimeout(() => setCopied(false), 2200);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ backgroundColor: "rgba(4, 6, 10, 0.78)", backdropFilter: "blur(8px)" }}
    >
      <div
        className="w-full max-w-lg rounded-3xl border shadow-2xl p-6 space-y-5"
        style={{
          backgroundColor: "var(--surface)",
          borderColor: "var(--border-strong)",
        }}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <Link2 className="w-4 h-4" style={{ color: "var(--accent)" }} />
              <h2 className="font-display text-xl font-semibold">
                Zero-Server Encrypted Share Link
              </h2>
            </div>
            <p
              className="text-xs mt-1 leading-relaxed"
              style={{ color: "var(--text-muted)" }}
            >
              Your entire agreement lives exclusively inside the URL{" "}
              <code className="font-mono-num">#accord=</code> fragment — never
              uploaded to any database or server. Add a passphrase for
              AES-256-GCM encryption.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg cursor-pointer"
            style={{ color: "var(--text-muted)" }}
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <label className="text-xs font-semibold flex items-center gap-1.5">
              <Lock className="w-3.5 h-3.5" style={{ color: "var(--accent)" }} />
              Optional AES-256-GCM Passphrase
            </label>
            <button
              type="button"
              onClick={generateRandomKey}
              className="text-[11px] font-medium inline-flex items-center gap-1 cursor-pointer hover:underline"
              style={{ color: "var(--accent)" }}
            >
              <Sparkles className="w-3 h-3" />
              Generate Passphrase
            </button>
          </div>
          <input
            type="text"
            value={passphrase}
            onChange={(e) => setPassphrase(e.target.value)}
            placeholder="Leave empty for open link, or enter a secret passphrase..."
            className="w-full rounded-xl border px-3.5 py-2.5 text-sm font-mono-num focus:outline-none"
            style={{
              backgroundColor: "var(--bg)",
              borderColor: "var(--border-strong)",
              color: "var(--text)",
            }}
          />
          <p className="text-[11px]" style={{ color: "var(--text-muted)" }}>
            {passphrase.trim() ? (
              <span style={{ color: "var(--emerald)" }}>
                Encrypted with PBKDF2-SHA256 (60k rounds) + AES-256-GCM.
              </span>
            ) : (
              "Plain client-side URL fragment (anyone with the link can open it)."
            )}
          </p>
        </div>

        <div
          className="rounded-xl border p-3 font-mono-num text-[11px] break-all max-h-28 overflow-y-auto"
          style={{
            backgroundColor: "var(--bg)",
            borderColor: "var(--border)",
            color: "var(--text-muted)",
          }}
        >
          {busy ? "Encrypting locally..." : generatedUrl}
        </div>

        <div className="flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-xl text-xs font-medium border cursor-pointer"
            style={{ borderColor: "var(--border)", color: "var(--text-muted)" }}
          >
            Done
          </button>
          <button
            type="button"
            onClick={handleCopy}
            disabled={busy || !generatedUrl}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold cursor-pointer"
            style={{
              backgroundColor: "var(--accent)",
              color: "var(--accent-contrast)",
            }}
          >
            {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
            {copied ? "Link Copied!" : "Copy Zero-Server Link"}
          </button>
        </div>
      </div>
    </div>
  );
}

interface DecryptModalProps {
  open: boolean;
  error: string | null;
  onDecrypt: (passphrase: string) => void;
  onCancel: () => void;
}

export function DecryptHashModal({
  open,
  error,
  onDecrypt,
  onCancel,
}: DecryptModalProps) {
  const [pass, setPass] = useState("");
  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ backgroundColor: "rgba(4, 6, 10, 0.85)", backdropFilter: "blur(10px)" }}
    >
      <div
        className="w-full max-w-md rounded-3xl border p-6 space-y-4 shadow-2xl"
        style={{
          backgroundColor: "var(--surface)",
          borderColor: "var(--border-strong)",
        }}
      >
        <div className="flex items-center gap-2.5">
          <Unlock className="w-5 h-5" style={{ color: "var(--accent)" }} />
          <h2 className="font-display text-xl font-semibold">
            Unlock Encrypted Accord
          </h2>
        </div>
        <p className="text-xs leading-relaxed" style={{ color: "var(--text-muted)" }}>
          This link carries an AES-256-GCM encrypted EQUINOX agreement inside its
          URL fragment. Enter the shared passphrase to decrypt it locally on your
          device.
        </p>
        <input
          type="password"
          value={pass}
          onChange={(e) => setPass(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && pass.trim()) onDecrypt(pass);
          }}
          placeholder="Enter shared passphrase..."
          autoFocus
          className="w-full rounded-xl border px-3.5 py-2.5 text-sm font-mono-num focus:outline-none"
          style={{
            backgroundColor: "var(--bg)",
            borderColor: "var(--border-strong)",
            color: "var(--text)",
          }}
        />
        {error && (
          <p className="text-xs" style={{ color: "var(--rose)" }}>
            {error}
          </p>
        )}
        <div className="flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onCancel}
            className="px-3.5 py-2 rounded-xl text-xs border cursor-pointer"
            style={{ borderColor: "var(--border)", color: "var(--text-muted)" }}
          >
            Dismiss
          </button>
          <button
            type="button"
            onClick={() => onDecrypt(pass)}
            disabled={!pass.trim()}
            className="px-4 py-2 rounded-xl text-xs font-semibold cursor-pointer"
            style={{
              backgroundColor: "var(--accent)",
              color: "var(--accent-contrast)",
            }}
          >
            Decrypt Locally
          </button>
        </div>
      </div>
    </div>
  );
}

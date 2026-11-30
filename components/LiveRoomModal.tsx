"use client";

import React, { useState } from "react";
import { X, Radio, Users, ArrowRight, Sparkles, Loader2 } from "lucide-react";

interface LiveRoomModalProps {
  open: boolean;
  onClose: () => void;
  engineLabel: string;
  participantNames: string[];
  onCreateRoom: (title: string) => Promise<void>;
  onJoinRoom: (code: string) => Promise<void>;
}

export function LiveRoomModal({
  open,
  onClose,
  engineLabel,
  participantNames,
  onCreateRoom,
  onJoinRoom,
}: LiveRoomModalProps) {
  const [tab, setTab] = useState<"create" | "join">("create");
  const [title, setTitle] = useState("");
  const [joinCode, setJoinCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const handleCreate = async () => {
    setBusy(true);
    setError(null);
    try {
      await onCreateRoom(
        title.trim() || `${engineLabel} · ${participantNames.join(", ")}`
      );
      setTitle("");
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create room.");
    } finally {
      setBusy(false);
    }
  };

  const handleJoin = async () => {
    if (!joinCode.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await onJoinRoom(joinCode.trim().toUpperCase());
      setJoinCode("");
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not join room.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{
        backgroundColor: "rgba(4, 6, 10, 0.78)",
        backdropFilter: "blur(8px)",
      }}
    >
      <div
        className="w-full max-w-lg rounded-3xl border shadow-2xl overflow-hidden"
        style={{
          backgroundColor: "var(--surface)",
          borderColor: "var(--border-strong)",
        }}
      >
        <div
          className="flex items-center justify-between px-6 py-4 border-b"
          style={{ borderColor: "var(--border)" }}
        >
          <div className="flex items-center gap-2">
            <Radio className="w-4 h-4" style={{ color: "var(--emerald)" }} />
            <h2 className="font-display text-lg font-semibold">
              Live Multiplayer Sealed Room
            </h2>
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

        <div className="p-6 space-y-5">
          {/* Switcher */}
          <div
            className="grid grid-cols-2 gap-1.5 p-1 rounded-xl border"
            style={{
              backgroundColor: "var(--bg)",
              borderColor: "var(--border)",
            }}
          >
            <button
              type="button"
              onClick={() => {
                setTab("create");
                setError(null);
              }}
              className="py-2 rounded-lg text-xs font-semibold cursor-pointer transition-colors"
              style={{
                backgroundColor:
                  tab === "create" ? "var(--accent)" : "transparent",
                color:
                  tab === "create"
                    ? "var(--accent-contrast)"
                    : "var(--text-muted)",
              }}
            >
              Host New Room
            </button>
            <button
              type="button"
              onClick={() => {
                setTab("join");
                setError(null);
              }}
              className="py-2 rounded-lg text-xs font-semibold cursor-pointer transition-colors"
              style={{
                backgroundColor:
                  tab === "join" ? "var(--accent)" : "transparent",
                color:
                  tab === "join"
                    ? "var(--accent-contrast)"
                    : "var(--text-muted)",
              }}
            >
              Join by Room Code
            </button>
          </div>

          {tab === "create" ? (
            <div className="space-y-4">
              <p
                className="text-xs leading-relaxed"
                style={{ color: "var(--text-muted)" }}
              >
                Host a live{" "}
                <strong style={{ color: "var(--text)" }}>Supabase Realtime</strong>{" "}
                room using your current{" "}
                <strong style={{ color: "var(--accent)" }}>{engineLabel}</strong>{" "}
                setup ({participantNames.join(", ")}). Each person opens the
                invite link on their own device, enters their private numbers,
                and seals them. Everyone reveals simultaneously once all{" "}
                {participantNames.length} submit.
              </p>

              <div className="space-y-1.5">
                <label className="text-xs font-semibold">
                  Room Title (optional)
                </label>
                <input
                  type="text"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder={`e.g. ${engineLabel} — Apartment 4B`}
                  className="w-full rounded-xl border px-3.5 py-2.5 text-sm focus:outline-none"
                  style={{
                    backgroundColor: "var(--bg)",
                    borderColor: "var(--border-strong)",
                    color: "var(--text)",
                  }}
                />
              </div>

              <div
                className="rounded-xl border px-3.5 py-2.5 flex items-center gap-2 text-xs"
                style={{
                  backgroundColor: "var(--emerald-soft)",
                  borderColor:
                    "color-mix(in srgb, var(--emerald) 35%, transparent)",
                }}
              >
                <Users
                  className="w-4 h-4 shrink-0"
                  style={{ color: "var(--emerald)" }}
                />
                <span>
                  Participants: <strong>{participantNames.join(" · ")}</strong>
                </span>
              </div>

              {error && (
                <p className="text-xs" style={{ color: "var(--rose)" }}>
                  {error}
                </p>
              )}

              <button
                type="button"
                onClick={handleCreate}
                disabled={busy}
                className="w-full inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-xs font-semibold cursor-pointer disabled:opacity-60"
                style={{
                  backgroundColor: "var(--accent)",
                  color: "var(--accent-contrast)",
                }}
              >
                {busy ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Sparkles className="w-4 h-4" />
                )}
                {busy ? "Creating Realtime Room..." : "Create Live Sealed Room"}
              </button>
            </div>
          ) : (
            <div className="space-y-4">
              <p
                className="text-xs leading-relaxed"
                style={{ color: "var(--text-muted)" }}
              >
                Enter the 6-character code shared by your host (for example,{" "}
                <code className="font-mono-num">EQX-7K4M</code>) to join their
                live room and submit your sealed valuation from your own device.
              </p>

              <div className="space-y-1.5">
                <label className="text-xs font-semibold">Room Code</label>
                <input
                  type="text"
                  value={joinCode}
                  onChange={(e) => setJoinCode(e.target.value.toUpperCase())}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && joinCode.trim()) handleJoin();
                  }}
                  placeholder="EQX-XXXX"
                  autoFocus
                  className="w-full rounded-xl border px-3.5 py-2.5 text-sm font-mono-num uppercase tracking-wider focus:outline-none"
                  style={{
                    backgroundColor: "var(--bg)",
                    borderColor: "var(--border-strong)",
                    color: "var(--text)",
                  }}
                />
              </div>

              {error && (
                <p className="text-xs" style={{ color: "var(--rose)" }}>
                  {error}
                </p>
              )}

              <button
                type="button"
                onClick={handleJoin}
                disabled={busy || !joinCode.trim()}
                className="w-full inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-xs font-semibold cursor-pointer disabled:opacity-60"
                style={{
                  backgroundColor: "var(--accent)",
                  color: "var(--accent-contrast)",
                }}
              >
                {busy ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <ArrowRight className="w-4 h-4" />
                )}
                {busy ? "Connecting..." : "Join Live Room"}
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

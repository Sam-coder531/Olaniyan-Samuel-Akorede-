"use client";

import React, { useState } from "react";
import {
  Radio,
  Copy,
  Check,
  CheckCircle2,
  Clock,
  LogOut,
  RefreshCw,
} from "lucide-react";
import { EquinoxRoomRecord } from "@/lib/supabase/client";

interface LiveRoomBarProps {
  room: EquinoxRoomRecord;
  participantNames: string[];
  onRefresh: () => void;
  onLeave: () => void;
}

export function LiveRoomBar({
  room,
  participantNames,
  onRefresh,
  onLeave,
}: LiveRoomBarProps) {
  const [copied, setCopied] = useState(false);

  const sealedCount = Object.keys(room.submissions || {}).length;
  const isResolved = room.status === "resolved";

  const copyInviteLink = async () => {
    const url = `${window.location.origin}${window.location.pathname}?room=${room.code}`;
    await navigator.clipboard.writeText(url);
    setCopied(true);
    setTimeout(() => setCopied(false), 2200);
  };

  return (
    <div
      className="rounded-2xl border p-4 space-y-3 no-print"
      style={{
        backgroundColor: isResolved ? "var(--emerald-soft)" : "var(--surface)",
        borderColor: isResolved
          ? "color-mix(in srgb, var(--emerald) 45%, transparent)"
          : "color-mix(in srgb, var(--accent) 45%, transparent)",
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <span
            className="w-2.5 h-2.5 rounded-full shrink-0 animate-pulse"
            style={{
              backgroundColor: isResolved ? "var(--emerald)" : "var(--accent)",
            }}
          />
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1 text-xs font-bold font-mono-num px-2 py-0.5 rounded-md" style={{ backgroundColor: "var(--bg)", color: "var(--accent)" }}>
                <Radio className="w-3 h-3" />
                {room.code}
              </span>
              <span className="text-sm font-semibold truncate">{room.title}</span>
            </div>
            <p className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
              {isResolved
                ? `All ${room.participant_count} sealed submissions received via Supabase Realtime — fair outcome unlocked for everyone!`
                : `Live Supabase Realtime Room (${sealedCount}/${room.participant_count} sealed). Each participant enters their own row below and clicks Seal.`}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={copyInviteLink}
            className="inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold cursor-pointer"
            style={{
              backgroundColor: "var(--accent)",
              color: "var(--accent-contrast)",
            }}
          >
            {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
            {copied ? "Invite Link Copied!" : "Copy Room Invite Link"}
          </button>

          <button
            type="button"
            onClick={onRefresh}
            title="Sync room state"
            className="p-1.5 rounded-xl border cursor-pointer"
            style={{
              backgroundColor: "var(--surface-elevated)",
              borderColor: "var(--border-strong)",
            }}
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </button>

          <button
            type="button"
            onClick={onLeave}
            className="inline-flex items-center gap-1 rounded-xl border px-2.5 py-1.5 text-xs font-medium cursor-pointer"
            style={{
              backgroundColor: "var(--surface-elevated)",
              borderColor: "var(--border)",
              color: "var(--text-muted)",
            }}
          >
            <LogOut className="w-3.5 h-3.5" />
            Leave
          </button>
        </div>
      </div>

      {/* Live participant seal pills */}
      <div className="flex flex-wrap gap-2">
        {participantNames.map((name, idx) => {
          const entry = room.submissions?.[String(idx)];
          return (
            <div
              key={`${name}-${idx}`}
              className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs"
              style={{
                backgroundColor: entry ? "var(--emerald-soft)" : "var(--bg)",
                borderColor: entry
                  ? "color-mix(in srgb, var(--emerald) 35%, transparent)"
                  : "var(--border)",
                color: entry ? "var(--emerald)" : "var(--text-muted)",
              }}
            >
              {entry ? (
                <CheckCircle2 className="w-3.5 h-3.5" />
              ) : (
                <Clock className="w-3.5 h-3.5 opacity-60" />
              )}
              <span className="font-medium">{name}</span>
              <span className="font-mono-num text-[10px] opacity-80">
                {entry ? "sealed" : "waiting"}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

"use client";

import React from "react";
import {
  Plus,
  Trash2,
  Lock,
  CheckCircle2,
  ArrowRight,
  Sparkles,
  Landmark,
} from "lucide-react";
import { KnasterInput, KnasterResult } from "@/lib/engines/types";
import { KNASTER_PRESETS } from "@/lib/engines/presets";
import { TheoremBadges } from "../TheoremBadges";
import { EnvyMatrix } from "../EnvyMatrix";

interface KnasterEstateViewProps {
  data: KnasterInput;
  result: KnasterResult;
  onChange: (next: KnasterInput) => void;
  blindMode: boolean;
  sealedMap: Record<number, string>;
  allRevealed: boolean;
  onSealPerson: (idx: number) => void;
}

const CURRENCIES = ["$", "€", "£", "₦", "¥", "₹"];

function fmtMoney(val: number, currency: string): string {
  const sign = val < -0.005 ? "-" : "";
  const abs = Math.abs(val);
  return `${sign}${currency}${Math.round(abs).toLocaleString("en-US")}`;
}

export function KnasterEstateView({
  data,
  result,
  onChange,
  blindMode,
  sealedMap,
  allRevealed,
  onSealPerson,
}: KnasterEstateViewProps) {
  const n = data.people.length;
  const m = data.items.length;
  const resultsHidden = blindMode && !allRevealed;

  const updatePerson = (idx: number, name: string) => {
    const people = [...data.people];
    people[idx] = name;
    onChange({ ...data, people });
  };

  const updateItem = (idx: number, name: string) => {
    const items = [...data.items];
    items[idx] = name;
    onChange({ ...data, items });
  };

  const updateBid = (pIdx: number, iIdx: number, raw: number) => {
    const bids = data.bids.map((row, i) =>
      i === pIdx
        ? row.map((v, j) => (j === iIdx ? Math.max(0, Number.isFinite(raw) ? raw : 0) : v))
        : row
    );
    onChange({ ...data, bids });
  };

  const addPerson = () => {
    if (n >= 7) return;
    const avgBids = data.items.map((_, j) => {
      const colSum = data.bids.reduce((s, r) => s + (r[j] ?? 0), 0);
      return Math.round(colSum / Math.max(1, n));
    });
    onChange({
      ...data,
      people: [...data.people, `Party ${n + 1}`],
      bids: [...data.bids, avgBids],
    });
  };

  const removePerson = (idx: number) => {
    if (n <= 2) return;
    onChange({
      ...data,
      people: data.people.filter((_, i) => i !== idx),
      bids: data.bids.filter((_, i) => i !== idx),
    });
  };

  const addItem = () => {
    if (m >= 8) return;
    onChange({
      ...data,
      items: [...data.items, `Asset ${m + 1}`],
      bids: data.bids.map((row) => [...row, 50000]),
    });
  };

  const removeItem = (idx: number) => {
    if (m <= 1) return;
    onChange({
      ...data,
      items: data.items.filter((_, j) => j !== idx),
      bids: data.bids.map((row) => row.filter((_, j) => j !== idx)),
    });
  };

  return (
    <div className="space-y-6">
      {/* Presets & Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className="text-[11px] font-semibold uppercase tracking-wider mr-1"
            style={{ color: "var(--text-muted)" }}
          >
            Scenarios:
          </span>
          {KNASTER_PRESETS.map((preset) => (
            <button
              key={preset.label}
              type="button"
              onClick={() => onChange(preset.data)}
              className="rounded-xl border px-3 py-1.5 text-xs font-medium cursor-pointer hover:opacity-90"
              style={{
                backgroundColor: "var(--surface-elevated)",
                borderColor: "var(--border)",
              }}
            >
              {preset.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2">
          <select
            value={data.currency}
            onChange={(e) => onChange({ ...data, currency: e.target.value })}
            aria-label="Currency"
            className="rounded-xl border px-2.5 py-1.5 text-xs font-semibold cursor-pointer focus:outline-none"
            style={{
              backgroundColor: "var(--surface)",
              borderColor: "var(--border-strong)",
            }}
          >
            {CURRENCIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={addPerson}
            disabled={n >= 7}
            className="inline-flex items-center gap-1 rounded-xl border px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-40"
            style={{
              backgroundColor: "var(--surface-elevated)",
              borderColor: "var(--border-strong)",
            }}
          >
            <Plus className="w-3.5 h-3.5" />
            Add Heir
          </button>

          <button
            type="button"
            onClick={addItem}
            disabled={m >= 8}
            className="inline-flex items-center gap-1 rounded-xl border px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-40"
            style={{
              backgroundColor: "var(--surface-elevated)",
              borderColor: "var(--border-strong)",
            }}
          >
            <Plus className="w-3.5 h-3.5" />
            Add Asset
          </button>
        </div>
      </div>

      {/* Sealed Bids Table */}
      <div
        className="rounded-2xl border p-4 sm:p-5 space-y-4"
        style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold">
              Confidential Sealed Asset Valuations ({data.currency})
            </h3>
            <p className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
              Each participant independently estimates what each indivisible asset
              is worth to them. Higher bids win items; lower bidders receive cash
              + an equal share of the mathematical surplus.
            </p>
          </div>
          <span
            className="text-[11px] font-mono-num px-2.5 py-1 rounded-lg border"
            style={{
              backgroundColor: "var(--surface-elevated)",
              borderColor: "var(--border)",
              color: "var(--text-muted)",
            }}
          >
            Knaster–Steinhaus Sealed-Bid (1946)
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse min-w-[580px]">
            <thead>
              <tr>
                <th className="text-left pb-2.5 pr-3 w-36 font-medium" style={{ color: "var(--text-muted)" }}>
                  Participant
                </th>
                {data.items.map((item, j) => (
                  <th key={`kh-${j}`} className="pb-2.5 px-1.5 text-left">
                    <div className="flex items-center gap-1">
                      <input
                        type="text"
                        value={item}
                        onChange={(e) => updateItem(j, e.target.value)}
                        className="w-full rounded-lg border px-2 py-1.5 text-xs font-semibold focus:outline-none"
                        style={{
                          backgroundColor: "var(--bg)",
                          borderColor: "var(--border)",
                        }}
                      />
                      {m > 1 && (
                        <button
                          type="button"
                          onClick={() => removeItem(j)}
                          className="p-1 opacity-40 hover:opacity-100 cursor-pointer"
                          style={{ color: "var(--rose)" }}
                        >
                          <Trash2 className="w-3 h-3" />
                        </button>
                      )}
                    </div>
                  </th>
                ))}
                {blindMode && !allRevealed && (
                  <th className="pb-2.5 pl-2 text-right w-28 font-medium" style={{ color: "var(--text-muted)" }}>
                    Seal
                  </th>
                )}
              </tr>
            </thead>
            <tbody>
              {data.people.map((person, i) => {
                const isSealed = blindMode && !allRevealed && Boolean(sealedMap[i]);
                return (
                  <tr key={`kp-${i}`} className="border-t" style={{ borderColor: "var(--border)" }}>
                    <td className="py-2.5 pr-3">
                      <div className="flex items-center gap-1.5">
                        <input
                          type="text"
                          value={person}
                          onChange={(e) => updatePerson(i, e.target.value)}
                          className="w-full rounded-lg border px-2.5 py-1.5 text-xs font-semibold focus:outline-none"
                          style={{
                            backgroundColor: "var(--bg)",
                            borderColor: "var(--border)",
                          }}
                        />
                        {n > 2 && (
                          <button
                            type="button"
                            onClick={() => removePerson(i)}
                            className="p-1 opacity-40 hover:opacity-100 cursor-pointer"
                            style={{ color: "var(--rose)" }}
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </td>

                    {isSealed ? (
                      <td colSpan={m} className="py-2.5 px-2">
                        <div
                          className="rounded-xl border px-3 py-2 flex items-center justify-between text-xs"
                          style={{
                            backgroundColor: "var(--emerald-soft)",
                            borderColor: "color-mix(in srgb, var(--emerald) 35%, transparent)",
                          }}
                        >
                          <span className="inline-flex items-center gap-1.5 font-medium" style={{ color: "var(--emerald)" }}>
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            Sealed Bid Committed
                          </span>
                          <span className="font-mono-num text-[11px] opacity-80">
                            {sealedMap[i]}
                          </span>
                        </div>
                      </td>
                    ) : (
                      data.items.map((_, j) => (
                        <td key={`kb-${i}-${j}`} className="py-2.5 px-1.5">
                          <div
                            className="flex items-center rounded-lg border px-2 py-1.5"
                            style={{
                              backgroundColor: "var(--bg)",
                              borderColor: "var(--border)",
                            }}
                          >
                            <span className="text-[11px] mr-1" style={{ color: "var(--text-muted)" }}>
                              {data.currency}
                            </span>
                            <input
                              type="number"
                              min={0}
                              step={1000}
                              value={data.bids[i]?.[j] ?? 0}
                              onChange={(e) => updateBid(i, j, Number(e.target.value))}
                              className="w-full bg-transparent text-right font-mono-num text-xs focus:outline-none"
                            />
                          </div>
                        </td>
                      ))
                    )}

                    {blindMode && !allRevealed && (
                      <td className="py-2.5 pl-2 text-right">
                        {isSealed ? (
                          <span className="text-[11px] font-medium" style={{ color: "var(--emerald)" }}>
                            Locked
                          </span>
                        ) : (
                          <button
                            type="button"
                            onClick={() => onSealPerson(i)}
                            className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-[11px] font-semibold cursor-pointer"
                            style={{
                              backgroundColor: "var(--accent)",
                              color: "var(--accent-contrast)",
                            }}
                          >
                            <Lock className="w-3 h-3" />
                            Seal
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Results */}
      {resultsHidden ? (
        <div
          className="rounded-2xl border p-8 text-center space-y-2"
          style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
        >
          <Lock className="w-8 h-8 mx-auto" style={{ color: "var(--accent)" }} />
          <h3 className="font-display text-xl font-semibold">
            Sealed-Bid Auction Locked
          </h3>
          <p className="text-xs max-w-md mx-auto" style={{ color: "var(--text-muted)" }}>
            Seal every participant&apos;s bids before revealing the estate split
            and cash settlements.
          </p>
        </div>
      ) : (
        <div className="space-y-5">
          {/* Knaster Surplus Hero Strip */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div
              className="rounded-2xl border p-4"
              style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
            >
              <div className="text-[11px] uppercase tracking-wider font-semibold" style={{ color: "var(--text-muted)" }}>
                Allocated Estate Value
              </div>
              <div className="font-mono-num text-2xl font-bold mt-1" style={{ color: "var(--accent)" }}>
                {fmtMoney(result.totalEstateWinningValue, data.currency)}
              </div>
              <div className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
                every asset goes to its highest appraiser
              </div>
            </div>

            <div
              className="rounded-2xl border p-4"
              style={{
                backgroundColor: "var(--emerald-soft)",
                borderColor: "color-mix(in srgb, var(--emerald) 35%, transparent)",
              }}
            >
              <div className="text-[11px] uppercase tracking-wider font-semibold flex items-center gap-1.5">
                <Sparkles className="w-3.5 h-3.5" style={{ color: "var(--emerald)" }} />
                Mathematical Surplus Pool
              </div>
              <div className="font-mono-num text-2xl font-bold mt-1" style={{ color: "var(--emerald)" }}>
                +{fmtMoney(result.totalSurplus, data.currency)}
              </div>
              <div className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
                pure value created by differing tastes
              </div>
            </div>

            <div
              className="rounded-2xl border p-4"
              style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
            >
              <div className="text-[11px] uppercase tracking-wider font-semibold" style={{ color: "var(--text-muted)" }}>
                Bonus Dividend Per Person
              </div>
              <div className="font-mono-num text-2xl font-bold mt-1" style={{ color: "var(--emerald)" }}>
                +{fmtMoney(result.surplusPerPerson, data.currency)}
              </div>
              <div className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
                added ON TOP of each person&apos;s fair 1/{n} share
              </div>
            </div>
          </div>

          <TheoremBadges theorems={result.theorems} />

          {/* Participant Outcome Cards */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
            {result.outcomes.map((o) => (
              <div
                key={o.personIndex}
                className="rounded-2xl border p-4 space-y-3"
                style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-semibold text-sm">{o.person}</div>
                    <div className="text-xs" style={{ color: "var(--text-muted)" }}>
                      Fair 1/{n} Baseline:{" "}
                      <span className="font-mono-num">
                        {fmtMoney(o.fairShare, data.currency)}
                      </span>
                    </div>
                  </div>
                  <div className="text-right">
                    <div
                      className="font-mono-num text-base font-bold px-2.5 py-1 rounded-lg"
                      style={{
                        backgroundColor:
                          o.netCash >= 0 ? "var(--emerald-soft)" : "var(--accent-soft)",
                        color: o.netCash >= 0 ? "var(--emerald)" : "var(--accent)",
                      }}
                    >
                      {o.netCash >= 0
                        ? `Receives ${fmtMoney(o.netCash, data.currency)}`
                        : `Pays ${fmtMoney(-o.netCash, data.currency)}`}
                    </div>
                  </div>
                </div>

                {/* Items Won */}
                <div className="space-y-1.5">
                  <div className="text-[11px] uppercase tracking-wider font-semibold" style={{ color: "var(--text-muted)" }}>
                    Assets Awarded
                  </div>
                  {o.itemsWon.length === 0 ? (
                    <div className="text-xs italic" style={{ color: "var(--text-subtle)" }}>
                      No physical assets — compensated in full cash + surplus bonus
                    </div>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {o.itemsWon.map((it, idx) => (
                        <span
                          key={idx}
                          className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs"
                          style={{
                            backgroundColor: "var(--surface-elevated)",
                            borderColor: "var(--border)",
                          }}
                        >
                          <Landmark className="w-3 h-3" style={{ color: "var(--accent)" }} />
                          <span>{it.item}</span>
                          <span className="font-mono-num text-[11px]" style={{ color: "var(--text-muted)" }}>
                            ({fmtMoney(it.bid, data.currency)})
                          </span>
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                <div
                  className="pt-2.5 border-t flex items-center justify-between text-xs"
                  style={{ borderColor: "var(--border)" }}
                >
                  <span style={{ color: "var(--text-muted)" }}>
                    Final Total Perceived Value
                  </span>
                  <span className="font-mono-num font-bold" style={{ color: "var(--emerald)" }}>
                    {fmtMoney(o.finalTotalValue, data.currency)}{" "}
                    <span className="text-[11px] font-normal">
                      (+{o.gainOverFairPct.toFixed(1)}% vs fair share)
                    </span>
                  </span>
                </div>
              </div>
            ))}
          </div>

          {/* Minimal Peer-to-Peer Settlement Transfers */}
          {result.transfers.length > 0 && (
            <div
              className="rounded-2xl border p-4 sm:p-5 space-y-3"
              style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
            >
              <h3 className="text-sm font-semibold">
                Minimal Peer-to-Peer Cash Settlement ({result.transfers.length}{" "}
                transfer{result.transfers.length === 1 ? "" : "s"} total)
              </h3>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                {result.transfers.map((tr, idx) => (
                  <div
                    key={idx}
                    className="rounded-xl border px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs"
                    style={{
                      backgroundColor: "var(--surface-elevated)",
                      borderColor: "var(--border)",
                    }}
                  >
                    <div className="flex items-center gap-1.5 font-semibold min-w-0">
                      <span className="truncate">{tr.from}</span>
                      <ArrowRight
                        className="w-3.5 h-3.5 shrink-0"
                        style={{ color: "var(--accent)" }}
                      />
                      <span className="truncate">{tr.to}</span>
                    </div>
                    <span
                      className="font-mono-num font-bold shrink-0"
                      style={{ color: "var(--accent)" }}
                    >
                      {fmtMoney(tr.amount, data.currency)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          <EnvyMatrix data={result.envyMatrix} />
        </div>
      )}
    </div>
  );
}

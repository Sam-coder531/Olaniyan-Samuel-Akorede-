"use client";

import React from "react";
import {
  Plus,
  Trash2,
  Home,
  Sparkles,
  Lock,
  CheckCircle2,
  Scale,
} from "lucide-react";
import { RentHarmonyInput, RentHarmonyResult } from "@/lib/engines/types";
import { RENT_PRESETS } from "@/lib/engines/presets";
import { TheoremBadges } from "../TheoremBadges";
import { EnvyMatrix } from "../EnvyMatrix";

interface RentHarmonyViewProps {
  data: RentHarmonyInput;
  result: RentHarmonyResult;
  onChange: (next: RentHarmonyInput) => void;
  blindMode: boolean;
  sealedMap: Record<number, string>;
  allRevealed: boolean;
  onSealPerson: (idx: number) => void;
}

const CURRENCIES = ["$", "€", "£", "₦", "¥", "₹"];

function fmtMoney(val: number, currency: string): string {
  const sign = val < -0.005 ? "-" : "";
  const abs = Math.abs(val);
  return `${sign}${currency}${abs >= 1000 ? Math.round(abs).toLocaleString("en-US") : abs.toFixed(0)}`;
}

export function RentHarmonyView({
  data,
  result,
  onChange,
  blindMode,
  sealedMap,
  allRevealed,
  onSealPerson,
}: RentHarmonyViewProps) {
  const n = data.people.length;
  const resultsHidden = blindMode && !allRevealed;

  const updatePerson = (idx: number, name: string) => {
    const people = [...data.people];
    people[idx] = name;
    onChange({ ...data, people });
  };

  const updateRoom = (idx: number, name: string) => {
    const rooms = [...data.rooms];
    rooms[idx] = name;
    onChange({ ...data, rooms });
  };

  const updateValuation = (pIdx: number, rIdx: number, raw: number) => {
    const valuations = data.valuations.map((row, i) =>
      i === pIdx
        ? row.map((v, j) => (j === rIdx ? Math.max(0, Number.isFinite(raw) ? raw : 0) : v))
        : row
    );
    onChange({ ...data, valuations });
  };

  const normalizeRow = (pIdx: number) => {
    const row = data.valuations[pIdx] || [];
    const sum = row.reduce((a, b) => a + b, 0);
    if (sum <= 0 || data.totalRent <= 0) return;
    const scaled = row.map((v) => Math.round((v / sum) * data.totalRent));
    // Fix rounding diff on largest cell
    const diff = data.totalRent - scaled.reduce((a, b) => a + b, 0);
    if (scaled.length > 0) {
      const maxIdx = scaled.indexOf(Math.max(...scaled));
      scaled[maxIdx] += diff;
    }
    const valuations = data.valuations.map((r, i) => (i === pIdx ? scaled : r));
    onChange({ ...data, valuations });
  };

  const addPair = () => {
    if (n >= 7) return;
    const avg = Math.round(data.totalRent / (n + 1));
    const people = [...data.people, `Roommate ${n + 1}`];
    const rooms = [...data.rooms, `Room ${n + 1}`];
    const valuations = data.valuations.map((row) => [...row, avg]);
    valuations.push(new Array(n + 1).fill(avg));
    onChange({ ...data, people, rooms, valuations });
  };

  const removePair = (idx: number) => {
    if (n <= 2) return;
    const people = data.people.filter((_, i) => i !== idx);
    const rooms = data.rooms.filter((_, i) => i !== idx);
    const valuations = data.valuations
      .filter((_, i) => i !== idx)
      .map((row) => row.filter((_, j) => j !== idx));
    onChange({ ...data, people, rooms, valuations });
  };

  return (
    <div className="space-y-6">
      {/* Presets & Rent Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className="text-[11px] font-semibold uppercase tracking-wider mr-1"
            style={{ color: "var(--text-muted)" }}
          >
            Scenarios:
          </span>
          {RENT_PRESETS.map((preset) => (
            <button
              key={preset.label}
              type="button"
              onClick={() => onChange(preset.data)}
              className="rounded-xl border px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer hover:opacity-90"
              style={{
                backgroundColor: "var(--surface-elevated)",
                borderColor: "var(--border)",
                color: "var(--text)",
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
              color: "var(--text)",
            }}
          >
            {CURRENCIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>

          <label
            className="inline-flex items-center gap-2 rounded-xl border px-3 py-1.5 text-xs"
            style={{
              backgroundColor: "var(--surface)",
              borderColor: "var(--border-strong)",
            }}
          >
            <span style={{ color: "var(--text-muted)" }}>Total Rent</span>
            <input
              type="number"
              min={0}
              step={50}
              value={data.totalRent}
              onChange={(e) =>
                onChange({ ...data, totalRent: Math.max(0, Number(e.target.value) || 0) })
              }
              className="w-24 bg-transparent text-right font-mono-num font-semibold focus:outline-none"
            />
          </label>

          <button
            type="button"
            onClick={addPair}
            disabled={n >= 7}
            className="inline-flex items-center gap-1 rounded-xl border px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-40"
            style={{
              backgroundColor: "var(--surface-elevated)",
              borderColor: "var(--border-strong)",
            }}
          >
            <Plus className="w-3.5 h-3.5" />
            Add Room
          </button>
        </div>
      </div>

      {/* Input Matrix Card */}
      <div
        className="rounded-2xl border p-4 sm:p-5 space-y-4"
        style={{
          backgroundColor: "var(--surface)",
          borderColor: "var(--border)",
        }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold">
              Private Room Valuations ({data.currency} per month)
            </h3>
            <p className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
              Each roommate enters what each room is worth to them (ideally
              summing to {fmtMoney(data.totalRent, data.currency)}).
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
            Hungarian O(n³) + Maximin Envy-Free LP
          </span>
        </div>

        {/* Room names header */}
        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse min-w-[540px]">
            <thead>
              <tr>
                <th className="text-left pb-2.5 pr-3 w-40 font-medium" style={{ color: "var(--text-muted)" }}>
                  Roommate
                </th>
                {data.rooms.map((room, rIdx) => (
                  <th key={`rh-${rIdx}`} className="pb-2.5 px-1.5 text-left">
                    <input
                      type="text"
                      value={room}
                      onChange={(e) => updateRoom(rIdx, e.target.value)}
                      className="w-full rounded-lg border px-2.5 py-1.5 text-xs font-semibold focus:outline-none"
                      style={{
                        backgroundColor: "var(--bg)",
                        borderColor: "var(--border)",
                        color: "var(--text)",
                      }}
                    />
                  </th>
                ))}
                <th className="pb-2.5 pl-2 text-right w-36 font-medium" style={{ color: "var(--text-muted)" }}>
                  Sum / Action
                </th>
              </tr>
            </thead>
            <tbody>
              {data.people.map((person, pIdx) => {
                const isSealed = blindMode && !allRevealed && Boolean(sealedMap[pIdx]);
                const rowSum = (data.valuations[pIdx] || []).reduce((a, b) => a + b, 0);
                const offTotal = Math.abs(rowSum - data.totalRent) > 1;

                return (
                  <tr
                    key={`p-${pIdx}`}
                    className="border-t"
                    style={{ borderColor: "var(--border)" }}
                  >
                    <td className="py-2.5 pr-3">
                      <div className="flex items-center gap-1.5">
                        <input
                          type="text"
                          value={person}
                          onChange={(e) => updatePerson(pIdx, e.target.value)}
                          className="w-full rounded-lg border px-2.5 py-1.5 text-xs font-semibold focus:outline-none"
                          style={{
                            backgroundColor: "var(--bg)",
                            borderColor: "var(--border)",
                            color: "var(--text)",
                          }}
                        />
                        {n > 2 && (
                          <button
                            type="button"
                            onClick={() => removePair(pIdx)}
                            title="Remove roommate & room"
                            className="p-1 rounded-md opacity-50 hover:opacity-100 cursor-pointer"
                            style={{ color: "var(--rose)" }}
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </td>

                    {isSealed ? (
                      <td
                        colSpan={data.rooms.length}
                        className="py-2.5 px-2"
                      >
                        <div
                          className="rounded-xl border px-3 py-2 flex items-center justify-between text-xs"
                          style={{
                            backgroundColor: "var(--emerald-soft)",
                            borderColor: "color-mix(in srgb, var(--emerald) 35%, transparent)",
                          }}
                        >
                          <span className="inline-flex items-center gap-1.5 font-medium" style={{ color: "var(--emerald)" }}>
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            Sealed behind Blind Curtain
                          </span>
                          <span className="font-mono-num text-[11px] opacity-80">
                            {sealedMap[pIdx]}
                          </span>
                        </div>
                      </td>
                    ) : (
                      data.rooms.map((_, rIdx) => (
                        <td key={`cell-${pIdx}-${rIdx}`} className="py-2.5 px-1.5">
                          <div
                            className="flex items-center rounded-lg border px-2.5 py-1.5"
                            style={{
                              backgroundColor: "var(--bg)",
                              borderColor: "var(--border)",
                            }}
                          >
                            <span
                              className="text-[11px] mr-1"
                              style={{ color: "var(--text-muted)" }}
                            >
                              {data.currency}
                            </span>
                            <input
                              type="number"
                              min={0}
                              step={25}
                              value={data.valuations[pIdx]?.[rIdx] ?? 0}
                              onChange={(e) =>
                                updateValuation(pIdx, rIdx, Number(e.target.value))
                              }
                              className="w-full bg-transparent text-right font-mono-num text-xs font-medium focus:outline-none"
                            />
                          </div>
                        </td>
                      ))
                    )}

                    <td className="py-2.5 pl-2 text-right">
                      {blindMode && !allRevealed ? (
                        isSealed ? (
                          <span className="text-[11px] font-medium" style={{ color: "var(--emerald)" }}>
                            Locked
                          </span>
                        ) : (
                          <button
                            type="button"
                            onClick={() => onSealPerson(pIdx)}
                            className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-[11px] font-semibold cursor-pointer"
                            style={{
                              backgroundColor: "var(--accent)",
                              color: "var(--accent-contrast)",
                            }}
                          >
                            <Lock className="w-3 h-3" />
                            Seal &amp; Hide
                          </button>
                        )
                      ) : (
                        <div className="flex items-center justify-end gap-1.5">
                          <span
                            className="font-mono-num text-[11px]"
                            style={{
                              color: offTotal ? "var(--accent)" : "var(--emerald)",
                            }}
                          >
                            {fmtMoney(rowSum, data.currency)}
                          </span>
                          {offTotal && (
                            <button
                              type="button"
                              onClick={() => normalizeRow(pIdx)}
                              title="Scale this person's valuations to sum to total rent"
                              className="rounded-md px-1.5 py-0.5 text-[10px] font-semibold border cursor-pointer"
                              style={{
                                borderColor: "var(--border-strong)",
                                color: "var(--accent)",
                              }}
                            >
                              Fit
                            </button>
                          )}
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Results Section */}
      {resultsHidden ? (
        <div
          className="rounded-2xl border p-8 text-center space-y-2"
          style={{
            backgroundColor: "var(--surface)",
            borderColor: "var(--border)",
          }}
        >
          <Lock
            className="w-8 h-8 mx-auto"
            style={{ color: "var(--accent)" }}
          />
          <h3 className="font-display text-xl font-semibold">
            Blind Curtain Active — Outcome Sealed
          </h3>
          <p
            className="text-xs max-w-md mx-auto leading-relaxed"
            style={{ color: "var(--text-muted)" }}
          >
            Have each roommate enter their private room valuations and click{" "}
            <strong>Seal &amp; Hide</strong> before handing over the device.
            Once all {n} seals are locked, click{" "}
            <strong>Unseal &amp; Resolve Now</strong> above.
          </p>
        </div>
      ) : (
        <div className="space-y-5">
          {/* Headline KPI Strip */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div
              className="rounded-2xl border p-4"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border)",
              }}
            >
              <div className="text-[11px] uppercase tracking-wider font-semibold" style={{ color: "var(--text-muted)" }}>
                Collective Satisfaction Created
              </div>
              <div className="mt-1 flex items-baseline gap-2">
                <span className="font-mono-num text-2xl font-bold" style={{ color: "var(--accent)" }}>
                  {fmtMoney(result.totalValuation, data.currency)}
                </span>
                <span className="text-xs" style={{ color: "var(--text-muted)" }}>
                  for {fmtMoney(result.totalRent, data.currency)} rent
                </span>
              </div>
            </div>

            <div
              className="rounded-2xl border p-4"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border)",
              }}
            >
              <div className="text-[11px] uppercase tracking-wider font-semibold" style={{ color: "var(--text-muted)" }}>
                Net Fairness Surplus
              </div>
              <div className="mt-1 flex items-baseline gap-2">
                <span
                  className="font-mono-num text-2xl font-bold"
                  style={{
                    color:
                      result.totalSurplus >= 0 ? "var(--emerald)" : "var(--rose)",
                  }}
                >
                  {result.totalSurplus >= 0 ? "+" : ""}
                  {fmtMoney(result.totalSurplus, data.currency)}
                </span>
                <span className="text-xs" style={{ color: "var(--text-muted)" }}>
                  shared across {n} roommates
                </span>
              </div>
            </div>

            <div
              className="rounded-2xl border p-4"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border)",
              }}
            >
              <div className="text-[11px] uppercase tracking-wider font-semibold" style={{ color: "var(--text-muted)" }}>
                Guaranteed Minimum Discount
              </div>
              <div className="mt-1 flex items-baseline gap-2">
                <span
                  className="font-mono-num text-2xl font-bold"
                  style={{ color: "var(--emerald)" }}
                >
                  {result.minSurplus >= 0 ? "+" : ""}
                  {fmtMoney(result.minSurplus, data.currency)}
                </span>
                <span className="text-xs" style={{ color: "var(--text-muted)" }}>
                  below personal value / mo
                </span>
              </div>
            </div>
          </div>

          <TheoremBadges theorems={result.theorems} />

          {/* Room Assignment Visual Cards */}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
            {result.assignments.map((a) => {
              const maxBar = Math.max(a.valuation, a.fairRent, 1);
              const valWidth = Math.max(4, (a.valuation / maxBar) * 100);
              const rentWidth = Math.max(4, (Math.max(0, a.fairRent) / maxBar) * 100);
              return (
                <div
                  key={`${a.personIndex}-${a.roomIndex}`}
                  className="rounded-2xl border p-4 space-y-3"
                  style={{
                    backgroundColor: "var(--surface)",
                    borderColor: "var(--border)",
                  }}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--accent)" }}>
                        {a.person}
                      </div>
                      <div className="flex items-center gap-1.5 mt-0.5 font-semibold text-sm">
                        <Home className="w-3.5 h-3.5 opacity-60" />
                        {a.room}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="font-mono-num text-xl font-bold">
                        {fmtMoney(a.fairRent, data.currency)}
                      </div>
                      <div className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                        fair monthly rent
                      </div>
                    </div>
                  </div>

                  {/* Visual Value vs Rent Bridge */}
                  <div className="space-y-1.5 text-[11px]">
                    <div className="flex justify-between">
                      <span style={{ color: "var(--text-muted)" }}>
                        Personal Valuation
                      </span>
                      <span className="font-mono-num">
                        {fmtMoney(a.valuation, data.currency)}
                      </span>
                    </div>
                    <div
                      className="h-2 rounded-full overflow-hidden"
                      style={{ backgroundColor: "var(--surface-elevated)" }}
                    >
                      <div
                        className="h-full rounded-full"
                        style={{
                          width: `${valWidth}%`,
                          backgroundColor: "var(--text-subtle)",
                        }}
                      />
                    </div>
                    <div className="flex justify-between pt-0.5">
                      <span style={{ color: "var(--text-muted)" }}>
                        Fair Rent Paid
                      </span>
                      <span className="font-mono-num font-semibold" style={{ color: "var(--accent)" }}>
                        {fmtMoney(a.fairRent, data.currency)}
                      </span>
                    </div>
                    <div
                      className="h-2 rounded-full overflow-hidden"
                      style={{ backgroundColor: "var(--surface-elevated)" }}
                    >
                      <div
                        className="h-full rounded-full"
                        style={{
                          width: `${rentWidth}%`,
                          backgroundColor: "var(--accent)",
                        }}
                      />
                    </div>
                  </div>

                  <div
                    className="rounded-xl px-3 py-2 flex items-center justify-between text-xs"
                    style={{
                      backgroundColor:
                        a.surplus >= 0 ? "var(--emerald-soft)" : "var(--rose-soft)",
                    }}
                  >
                    <span className="inline-flex items-center gap-1 font-medium">
                      <Sparkles
                        className="w-3.5 h-3.5"
                        style={{
                          color: a.surplus >= 0 ? "var(--emerald)" : "var(--rose)",
                        }}
                      />
                      Personal Surplus
                    </span>
                    <span
                      className="font-mono-num font-bold"
                      style={{
                        color: a.surplus >= 0 ? "var(--emerald)" : "var(--rose)",
                      }}
                    >
                      {a.surplus >= 0 ? "+" : ""}
                      {fmtMoney(a.surplus, data.currency)}/mo
                    </span>
                  </div>
                </div>
              );
            })}
          </div>

          {result.hasNegativeRent && (
            <div
              className="rounded-xl border px-4 py-3 text-xs flex items-center gap-2"
              style={{
                backgroundColor: "var(--accent-soft)",
                borderColor: "color-mix(in srgb, var(--accent) 35%, transparent)",
              }}
            >
              <Scale className="w-4 h-4 shrink-0" style={{ color: "var(--accent)" }} />
              <span>
                Note: One room carries a negative rent (subsidy) because valuation
                gaps exceed the total rent. Click <strong>Fit</strong> beside any
                roommate&apos;s sum to normalize their valuations to total rent.
              </span>
            </div>
          )}

          <EnvyMatrix data={result.envyMatrix} />
        </div>
      )}
    </div>
  );
}

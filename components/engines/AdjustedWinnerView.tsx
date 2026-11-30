"use client";

import React, { useMemo, useState } from "react";
import {
  Plus,
  Trash2,
  Lock,
  CheckCircle2,
  RotateCcw,
  Sparkles,
  ArrowLeftRight,
} from "lucide-react";
import { AdjustedWinnerInput, AdjustedWinnerResult } from "@/lib/engines/types";
import { solveAdjustedWinner } from "@/lib/engines/adjustedWinner";
import { ASSETS_PRESETS } from "@/lib/engines/presets";
import { TheoremBadges } from "../TheoremBadges";
import { EnvyMatrix } from "../EnvyMatrix";

interface AdjustedWinnerViewProps {
  data: AdjustedWinnerInput;
  result: AdjustedWinnerResult;
  onChange: (next: AdjustedWinnerInput) => void;
  blindMode: boolean;
  sealedMap: Record<number, string>;
  allRevealed: boolean;
  onSealPerson: (idx: number) => void;
}

export function AdjustedWinnerView({
  data,
  result: optimalResult,
  onChange,
  blindMode,
  sealedMap,
  allRevealed,
  onSealPerson,
}: AdjustedWinnerViewProps) {
  const [sandboxOverrides, setSandboxOverrides] = useState<
    Record<string, number> | undefined
  >(undefined);

  const activeResult = useMemo(
    () =>
      sandboxOverrides
        ? solveAdjustedWinner(data, sandboxOverrides)
        : optimalResult,
    [data, optimalResult, sandboxOverrides]
  );

  const resultsHidden = blindMode && !allRevealed;
  const sumA = data.items.reduce((s, it) => s + it.a, 0);
  const sumB = data.items.reduce((s, it) => s + it.b, 0);

  const handlePreset = (presetData: AdjustedWinnerInput) => {
    setSandboxOverrides(undefined);
    onChange(presetData);
  };

  const updateItem = (
    idx: number,
    patch: Partial<{ name: string; a: number; b: number }>
  ) => {
    setSandboxOverrides(undefined);
    const items = data.items.map((it, i) => (i === idx ? { ...it, ...patch } : it));
    onChange({ ...data, items });
  };

  const addItem = () => {
    if (data.items.length >= 12) return;
    setSandboxOverrides(undefined);
    const id = `item-${Date.now()}`;
    onChange({
      ...data,
      items: [...data.items, { id, name: `Asset ${data.items.length + 1}`, a: 10, b: 10 }],
    });
  };

  const removeItem = (idx: number) => {
    if (data.items.length <= 2) return;
    setSandboxOverrides(undefined);
    onChange({ ...data, items: data.items.filter((_, i) => i !== idx) });
  };

  const toggleSandboxOwner = (itemId: string) => {
    const base: Record<string, number> = {};
    for (const alloc of activeResult.allocations) {
      base[alloc.itemId] = alloc.shareA;
    }
    const cur = base[itemId] ?? 0;
    base[itemId] = cur >= 0.5 ? 0 : 1;
    setSandboxOverrides(base);
  };

  // SVG Pareto Frontier coordinate projection (0..100 -> chart space)
  const W = 380;
  const H = 260;
  const PAD = 38;
  const toX = (v: number) => PAD + (v / 100) * (W - PAD * 2);
  const toY = (v: number) => H - PAD - (v / 100) * (H - PAD * 2);

  const frontierPath = activeResult.paretoFrontier
    .map((pt, i) => `${i === 0 ? "M" : "L"} ${toX(pt.x).toFixed(1)} ${toY(pt.y).toFixed(1)}`)
    .join(" ");

  const frontierArea = activeResult.paretoFrontier.length
    ? `${frontierPath} L ${toX(100)} ${toY(0)} L ${toX(0)} ${toY(0)} Z`
    : "";

  const isSealedA = blindMode && !allRevealed && Boolean(sealedMap[0]);
  const isSealedB = blindMode && !allRevealed && Boolean(sealedMap[1]);

  return (
    <div className="space-y-6">
      {/* Presets */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className="text-[11px] font-semibold uppercase tracking-wider mr-1"
            style={{ color: "var(--text-muted)" }}
          >
            Scenarios:
          </span>
          {ASSETS_PRESETS.map((preset) => (
            <button
              key={preset.label}
              type="button"
              onClick={() => handlePreset(preset.data)}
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

        <button
          type="button"
          onClick={addItem}
          disabled={data.items.length >= 12}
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

      {/* Party Names & Point Allocation Table */}
      <div
        className="rounded-2xl border p-4 sm:p-5 space-y-4"
        style={{
          backgroundColor: "var(--surface)",
          borderColor: "var(--border)",
        }}
      >
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {/* Party A Header */}
          <div
            className="rounded-xl border p-3 flex items-center justify-between gap-2"
            style={{
              backgroundColor: "var(--bg)",
              borderColor: "var(--border)",
            }}
          >
            <div className="flex items-center gap-2 min-w-0">
              <span
                className="w-2.5 h-2.5 rounded-full shrink-0"
                style={{ backgroundColor: "var(--accent)" }}
              />
              <input
                type="text"
                value={data.partyA}
                onChange={(e) => onChange({ ...data, partyA: e.target.value })}
                className="bg-transparent text-sm font-semibold focus:outline-none w-full"
              />
            </div>
            {blindMode && !allRevealed ? (
              isSealedA ? (
                <span className="text-[11px] font-mono-num shrink-0" style={{ color: "var(--emerald)" }}>
                  <CheckCircle2 className="w-3.5 h-3.5 inline mr-1" />
                  {sealedMap[0]}
                </span>
              ) : (
                <button
                  type="button"
                  onClick={() => onSealPerson(0)}
                  className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold cursor-pointer shrink-0"
                  style={{
                    backgroundColor: "var(--accent)",
                    color: "var(--accent-contrast)",
                  }}
                >
                  <Lock className="w-3 h-3" />
                  Seal {data.partyA}
                </button>
              )
            ) : (
              <span
                className="font-mono-num text-xs shrink-0"
                style={{
                  color: sumA === 100 ? "var(--emerald)" : "var(--accent)",
                }}
              >
                {sumA} pts {sumA !== 100 ? "(auto-scaled)" : ""}
              </span>
            )}
          </div>

          {/* Party B Header */}
          <div
            className="rounded-xl border p-3 flex items-center justify-between gap-2"
            style={{
              backgroundColor: "var(--bg)",
              borderColor: "var(--border)",
            }}
          >
            <div className="flex items-center gap-2 min-w-0">
              <span
                className="w-2.5 h-2.5 rounded-full shrink-0"
                style={{ backgroundColor: "var(--sky)" }}
              />
              <input
                type="text"
                value={data.partyB}
                onChange={(e) => onChange({ ...data, partyB: e.target.value })}
                className="bg-transparent text-sm font-semibold focus:outline-none w-full"
              />
            </div>
            {blindMode && !allRevealed ? (
              isSealedB ? (
                <span className="text-[11px] font-mono-num shrink-0" style={{ color: "var(--emerald)" }}>
                  <CheckCircle2 className="w-3.5 h-3.5 inline mr-1" />
                  {sealedMap[1]}
                </span>
              ) : (
                <button
                  type="button"
                  onClick={() => onSealPerson(1)}
                  className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold cursor-pointer shrink-0"
                  style={{
                    backgroundColor: "var(--sky)",
                    color: "#06101e",
                  }}
                >
                  <Lock className="w-3 h-3" />
                  Seal {data.partyB}
                </button>
              )
            ) : (
              <span
                className="font-mono-num text-xs shrink-0"
                style={{
                  color: sumB === 100 ? "var(--emerald)" : "var(--sky)",
                }}
              >
                {sumB} pts {sumB !== 100 ? "(auto-scaled)" : ""}
              </span>
            )}
          </div>
        </div>

        {/* Item Sliders */}
        <div className="space-y-2.5">
          {data.items.map((item, idx) => (
            <div
              key={item.id}
              className="rounded-xl border p-3 grid grid-cols-1 lg:grid-cols-12 gap-3 items-center"
              style={{
                backgroundColor: "var(--surface-elevated)",
                borderColor: "var(--border)",
              }}
            >
              <div className="lg:col-span-4 flex items-center gap-2">
                <input
                  type="text"
                  value={item.name}
                  onChange={(e) => updateItem(idx, { name: e.target.value })}
                  className="w-full rounded-lg border px-2.5 py-1.5 text-xs font-semibold focus:outline-none"
                  style={{
                    backgroundColor: "var(--bg)",
                    borderColor: "var(--border)",
                    color: "var(--text)",
                  }}
                />
                {data.items.length > 2 && (
                  <button
                    type="button"
                    onClick={() => removeItem(idx)}
                    className="p-1 opacity-50 hover:opacity-100 cursor-pointer"
                    style={{ color: "var(--rose)" }}
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>

              {/* Party A Valuation */}
              <div className="lg:col-span-4 flex items-center gap-2.5">
                <span className="text-[11px] font-medium w-16 truncate" style={{ color: "var(--accent)" }}>
                  {data.partyA}
                </span>
                {isSealedA ? (
                  <div
                    className="flex-1 h-7 rounded-lg flex items-center justify-center text-[11px] font-mono-num"
                    style={{
                      backgroundColor: "var(--bg)",
                      color: "var(--emerald)",
                    }}
                  >
                    •••• SEALED ••••
                  </div>
                ) : (
                  <>
                    <input
                      type="range"
                      min={0}
                      max={100}
                      value={item.a}
                      onChange={(e) => updateItem(idx, { a: Number(e.target.value) })}
                      className="eqx-slider flex-1"
                    />
                    <input
                      type="number"
                      min={0}
                      max={100}
                      value={item.a}
                      onChange={(e) =>
                        updateItem(idx, { a: Math.max(0, Number(e.target.value) || 0) })
                      }
                      className="w-12 rounded-md border px-1.5 py-1 text-right font-mono-num text-xs focus:outline-none"
                      style={{
                        backgroundColor: "var(--bg)",
                        borderColor: "var(--border)",
                      }}
                    />
                  </>
                )}
              </div>

              {/* Party B Valuation */}
              <div className="lg:col-span-4 flex items-center gap-2.5">
                <span className="text-[11px] font-medium w-16 truncate" style={{ color: "var(--sky)" }}>
                  {data.partyB}
                </span>
                {isSealedB ? (
                  <div
                    className="flex-1 h-7 rounded-lg flex items-center justify-center text-[11px] font-mono-num"
                    style={{
                      backgroundColor: "var(--bg)",
                      color: "var(--emerald)",
                    }}
                  >
                    •••• SEALED ••••
                  </div>
                ) : (
                  <>
                    <input
                      type="range"
                      min={0}
                      max={100}
                      value={item.b}
                      onChange={(e) => updateItem(idx, { b: Number(e.target.value) })}
                      className="eqx-slider flex-1"
                    />
                    <input
                      type="number"
                      min={0}
                      max={100}
                      value={item.b}
                      onChange={(e) =>
                        updateItem(idx, { b: Math.max(0, Number(e.target.value) || 0) })
                      }
                      className="w-12 rounded-md border px-1.5 py-1 text-right font-mono-num text-xs focus:outline-none"
                      style={{
                        backgroundColor: "var(--bg)",
                        borderColor: "var(--border)",
                      }}
                    />
                  </>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Results & Interactive Pareto Geometry */}
      {resultsHidden ? (
        <div
          className="rounded-2xl border p-8 text-center space-y-2"
          style={{
            backgroundColor: "var(--surface)",
            borderColor: "var(--border)",
          }}
        >
          <Lock className="w-8 h-8 mx-auto" style={{ color: "var(--accent)" }} />
          <h3 className="font-display text-xl font-semibold">
            Private Point Budgets Sealed
          </h3>
          <p className="text-xs max-w-md mx-auto" style={{ color: "var(--text-muted)" }}>
            Both {data.partyA} and {data.partyB} must lock their private point
            budgets above before the Brams–Taylor Adjusted Winner engine reveals
            the optimal split.
          </p>
        </div>
      ) : (
        <div className="space-y-5">
          {/* Scoreboard + Surplus Highlight */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div
              className="rounded-2xl border p-4"
              style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
            >
              <div className="text-[11px] uppercase tracking-wider font-semibold" style={{ color: "var(--accent)" }}>
                {data.partyA}&apos;s Realized Share
              </div>
              <div className="font-mono-num text-3xl font-bold mt-1">
                {activeResult.totalA.toFixed(1)}%
              </div>
              <div className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
                of their own total valuation
              </div>
            </div>

            <div
              className="rounded-2xl border p-4"
              style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
            >
              <div className="text-[11px] uppercase tracking-wider font-semibold" style={{ color: "var(--sky)" }}>
                {data.partyB}&apos;s Realized Share
              </div>
              <div className="font-mono-num text-3xl font-bold mt-1">
                {activeResult.totalB.toFixed(1)}%
              </div>
              <div className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
                of their own total valuation
              </div>
            </div>

            <div
              className="rounded-2xl border p-4"
              style={{
                backgroundColor:
                  activeResult.surplusOverEqual >= 0
                    ? "var(--emerald-soft)"
                    : "var(--rose-soft)",
                borderColor:
                  activeResult.surplusOverEqual >= 0
                    ? "color-mix(in srgb, var(--emerald) 35%, transparent)"
                    : "color-mix(in srgb, var(--rose) 35%, transparent)",
              }}
            >
              <div className="text-[11px] uppercase tracking-wider font-semibold flex items-center gap-1.5">
                <Sparkles
                  className="w-3.5 h-3.5"
                  style={{
                    color:
                      activeResult.surplusOverEqual >= 0
                        ? "var(--emerald)"
                        : "var(--rose)",
                  }}
                />
                Free Value Created Above 50/50
              </div>
              <div
                className="font-mono-num text-3xl font-bold mt-1"
                style={{
                  color:
                    activeResult.surplusOverEqual >= 0
                      ? "var(--emerald)"
                      : "var(--rose)",
                }}
              >
                {activeResult.surplusOverEqual >= 0 ? "+" : ""}
                {activeResult.surplusOverEqual.toFixed(1)}%
              </div>
              <div className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
                extra satisfaction for EACH person
              </div>
            </div>
          </div>

          <TheoremBadges theorems={activeResult.theorems} />

          {/* Two-column: Interactive Asset Allocation Sandbox + Exact Pareto Frontier Geometry */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            {/* Allocation list with click-to-swap what-if */}
            <div
              className="lg:col-span-7 rounded-2xl border p-4 sm:p-5 space-y-3"
              style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-semibold">
                    Optimal Division{" "}
                    {sandboxOverrides && (
                      <span
                        className="ml-2 text-[11px] px-2 py-0.5 rounded-md font-semibold"
                        style={{
                          backgroundColor: "var(--rose-soft)",
                          color: "var(--rose)",
                        }}
                      >
                        What-If Override Active
                      </span>
                    )}
                  </h3>
                  <p className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
                    Click any asset&apos;s swap button to test a manual trade and
                    watch Envy &amp; Pareto proofs react live.
                  </p>
                </div>
                {sandboxOverrides && (
                  <button
                    type="button"
                    onClick={() => setSandboxOverrides(undefined)}
                    className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-semibold cursor-pointer"
                    style={{
                      backgroundColor: "var(--emerald)",
                      color: "#06140e",
                    }}
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    Restore Optimal
                  </button>
                )}
              </div>

              <div className="space-y-2">
                {activeResult.allocations.map((alloc) => {
                  const pctA = Math.round(alloc.shareA * 100);
                  const pctB = 100 - pctA;
                  return (
                    <div
                      key={alloc.itemId}
                      className="rounded-xl border p-3 space-y-2"
                      style={{
                        backgroundColor: "var(--surface-elevated)",
                        borderColor: alloc.isSplit
                          ? "color-mix(in srgb, var(--accent) 45%, transparent)"
                          : "var(--border)",
                      }}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="font-semibold text-xs truncate">
                            {alloc.name}
                          </span>
                          {alloc.isSplit && (
                            <span
                              className="text-[10px] font-semibold uppercase tracking-wider px-1.5 py-0.5 rounded"
                              style={{
                                backgroundColor: "var(--accent-soft)",
                                color: "var(--accent)",
                              }}
                            >
                              Boundary Split
                            </span>
                          )}
                        </div>
                        <button
                          type="button"
                          onClick={() => toggleSandboxOwner(alloc.itemId)}
                          title="Test flipping this asset in What-If sandbox"
                          className="inline-flex items-center gap-1 text-[11px] px-2 py-1 rounded-lg border cursor-pointer hover:opacity-90"
                          style={{
                            borderColor: "var(--border-strong)",
                            color: "var(--text-muted)",
                          }}
                        >
                          <ArrowLeftRight className="w-3 h-3" />
                          Test Swap
                        </button>
                      </div>

                      {/* Split visual bar */}
                      <div
                        className="h-2.5 rounded-full overflow-hidden flex"
                        style={{ backgroundColor: "var(--bg)" }}
                      >
                        <div
                          style={{
                            width: `${pctA}%`,
                            backgroundColor: "var(--accent)",
                            transition: "width 0.3s ease",
                          }}
                        />
                        <div
                          style={{
                            width: `${pctB}%`,
                            backgroundColor: "var(--sky)",
                            transition: "width 0.3s ease",
                          }}
                        />
                      </div>

                      <div className="flex items-center justify-between text-[11px] font-mono-num">
                        <span style={{ color: pctA > 0 ? "var(--accent)" : "var(--text-subtle)" }}>
                          {data.partyA}: {pctA}% ({alloc.pointsA.toFixed(1)} pts)
                        </span>
                        <span style={{ color: pctB > 0 ? "var(--sky)" : "var(--text-subtle)" }}>
                          {data.partyB}: {pctB}% ({alloc.pointsB.toFixed(1)} pts)
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Live SVG Pareto Frontier Proof */}
            <div
              className="lg:col-span-5 rounded-2xl border p-4 sm:p-5 flex flex-col justify-between"
              style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
            >
              <div>
                <h3 className="text-sm font-semibold">
                  Pareto Frontier &amp; Equity Geometry
                </h3>
                <p className="text-xs mt-0.5 leading-relaxed" style={{ color: "var(--text-muted)" }}>
                  The gold curve is the mathematical boundary of all achievable
                  allocations. Where it crosses the dashed 45° equity diagonal
                  is the unique Adjusted Winner equilibrium.
                </p>
              </div>

              <svg
                viewBox={`0 0 ${W} ${H}`}
                className="w-full h-auto my-3"
                role="img"
                aria-label="Pareto Frontier and Equity Balance Chart"
              >
                {/* Grid lines */}
                {[25, 50, 75, 100].map((v) => (
                  <g key={`grid-${v}`}>
                    <line
                      x1={toX(v)}
                      y1={toY(0)}
                      x2={toX(v)}
                      y2={toY(100)}
                      stroke="var(--border)"
                      strokeWidth="1"
                    />
                    <line
                      x1={toX(0)}
                      y1={toY(v)}
                      x2={toX(100)}
                      y2={toY(v)}
                      stroke="var(--border)"
                      strokeWidth="1"
                    />
                    <text
                      x={toX(v)}
                      y={H - 14}
                      textAnchor="middle"
                      fontSize="9"
                      fill="var(--text-muted)"
                    >
                      {v}%
                    </text>
                    <text
                      x={PAD - 8}
                      y={toY(v) + 3}
                      textAnchor="end"
                      fontSize="9"
                      fill="var(--text-muted)"
                    >
                      {v}%
                    </text>
                  </g>
                ))}

                {/* Feasible shaded region */}
                {frontierArea && (
                  <path
                    d={frontierArea}
                    fill="var(--accent)"
                    fillOpacity="0.1"
                  />
                )}

                {/* 45-degree equity diagonal */}
                <line
                  x1={toX(0)}
                  y1={toY(0)}
                  x2={toX(100)}
                  y2={toY(100)}
                  stroke="var(--emerald)"
                  strokeWidth="1.2"
                  strokeDasharray="4 4"
                  strokeOpacity="0.65"
                />

                {/* Naive 50/50 point */}
                <circle
                  cx={toX(50)}
                  cy={toY(50)}
                  r="4"
                  fill="var(--surface)"
                  stroke="var(--text-muted)"
                  strokeWidth="1.5"
                />
                <text
                  x={toX(50) + 7}
                  y={toY(50) + 12}
                  fontSize="9"
                  fill="var(--text-muted)"
                >
                  Naive 50/50
                </text>

                {/* Exact Pareto Frontier */}
                <path
                  d={frontierPath}
                  fill="none"
                  stroke="var(--accent)"
                  strokeWidth="2.4"
                  strokeLinejoin="round"
                />

                {/* Optimal Reference Point */}
                <circle
                  cx={toX(optimalResult.totalA)}
                  cy={toY(optimalResult.totalB)}
                  r="6"
                  fill="var(--emerald)"
                  fillOpacity="0.22"
                />
                <circle
                  cx={toX(optimalResult.totalA)}
                  cy={toY(optimalResult.totalB)}
                  r="3.5"
                  fill="var(--emerald)"
                />

                {/* Active Override Point if different */}
                {sandboxOverrides && (
                  <>
                    <line
                      x1={toX(optimalResult.totalA)}
                      y1={toY(optimalResult.totalB)}
                      x2={toX(activeResult.totalA)}
                      y2={toY(activeResult.totalB)}
                      stroke="var(--rose)"
                      strokeWidth="1.5"
                      strokeDasharray="2 2"
                    />
                    <circle
                      cx={toX(activeResult.totalA)}
                      cy={toY(activeResult.totalB)}
                      r="5"
                      fill="var(--rose)"
                    />
                  </>
                )}

                {/* Axis Titles */}
                <text
                  x={W / 2}
                  y={H - 2}
                  textAnchor="middle"
                  fontSize="10"
                  fontWeight="600"
                  fill="var(--accent)"
                >
                  {data.partyA} Value (%)
                </text>
                <text
                  x={12}
                  y={H / 2}
                  textAnchor="middle"
                  fontSize="10"
                  fontWeight="600"
                  fill="var(--sky)"
                  transform={`rotate(-90 12 ${H / 2})`}
                >
                  {data.partyB} Value (%)
                </text>
              </svg>

              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] pt-2 border-t" style={{ borderColor: "var(--border)", color: "var(--text-muted)" }}>
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: "var(--emerald)" }} />
                  EQUINOX Optimal ({optimalResult.totalA.toFixed(1)}%, {optimalResult.totalB.toFixed(1)}%)
                </span>
                {sandboxOverrides && (
                  <span className="inline-flex items-center gap-1.5" style={{ color: "var(--rose)" }}>
                    <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: "var(--rose)" }} />
                    Manual Swap ({activeResult.totalA.toFixed(1)}%, {activeResult.totalB.toFixed(1)}%)
                  </span>
                )}
              </div>
            </div>
          </div>

          <EnvyMatrix data={activeResult.envyMatrix} />
        </div>
      )}
    </div>
  );
}

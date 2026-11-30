"use client";

import React from "react";
import {
  Plus,
  Trash2,
  Lock,
  CheckCircle2,
  Minus,
  Sparkles,
  Scale,
} from "lucide-react";
import {
  QuadraticConsensusInput,
  QuadraticConsensusResult,
} from "@/lib/engines/types";
import { CONSENSUS_PRESETS } from "@/lib/engines/presets";
import { TheoremBadges } from "../TheoremBadges";

interface QuadraticConsensusViewProps {
  data: QuadraticConsensusInput;
  result: QuadraticConsensusResult;
  onChange: (next: QuadraticConsensusInput) => void;
  blindMode: boolean;
  sealedMap: Record<number, string>;
  allRevealed: boolean;
  onSealPerson: (idx: number) => void;
}

export function QuadraticConsensusView({
  data,
  result,
  onChange,
  blindMode,
  sealedMap,
  allRevealed,
  onSealPerson,
}: QuadraticConsensusViewProps) {
  const n = data.voters.length;
  const m = data.proposals.length;
  const budget = data.budgetPerVoter || 100;
  const resultsHidden = blindMode && !allRevealed;

  const adjustVote = (vIdx: number, pIdx: number, delta: number) => {
    const cur = data.votes[vIdx]?.[pIdx] ?? 0;
    const nextVal = cur + delta;
    const usedWithout = data.votes[vIdx].reduce(
      (s, v, j) => s + (j === pIdx ? 0 : v * v),
      0
    );
    if (usedWithout + nextVal * nextVal > budget) return; // enforces v^2 <= budget!

    const votes = data.votes.map((row, i) =>
      i === vIdx ? row.map((v, j) => (j === pIdx ? nextVal : v)) : row
    );
    onChange({ ...data, votes });
  };

  const addVoter = () => {
    if (n >= 8) return;
    onChange({
      ...data,
      voters: [...data.voters, `Voter ${n + 1}`],
      votes: [...data.votes, new Array(m).fill(0)],
    });
  };

  const removeVoter = (idx: number) => {
    if (n <= 2) return;
    onChange({
      ...data,
      voters: data.voters.filter((_, i) => i !== idx),
      votes: data.votes.filter((_, i) => i !== idx),
    });
  };

  const addProposal = () => {
    if (m >= 8) return;
    onChange({
      ...data,
      proposals: [
        ...data.proposals,
        {
          id: `prop-${Date.now()}`,
          name: `Proposal ${m + 1}`,
          description: "Describe this option...",
        },
      ],
      votes: data.votes.map((row) => [...row, 0]),
    });
  };

  const removeProposal = (idx: number) => {
    if (m <= 2) return;
    onChange({
      ...data,
      proposals: data.proposals.filter((_, j) => j !== idx),
      votes: data.votes.map((row) => row.filter((_, j) => j !== idx)),
    });
  };

  const maxAbsScore = Math.max(
    1,
    ...result.proposals.map((p) => Math.abs(p.quadraticScore))
  );

  return (
    <div className="space-y-6">
      {/* Presets & Pool Budget */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className="text-[11px] font-semibold uppercase tracking-wider mr-1"
            style={{ color: "var(--text-muted)" }}
          >
            Scenarios:
          </span>
          {CONSENSUS_PRESETS.map((preset) => (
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

        <div className="flex flex-wrap items-center gap-2">
          <label
            className="inline-flex items-center gap-2 rounded-xl border px-3 py-1.5 text-xs"
            style={{
              backgroundColor: "var(--surface)",
              borderColor: "var(--border-strong)",
            }}
          >
            <span style={{ color: "var(--text-muted)" }}>
              Pool ({data.currency})
            </span>
            <input
              type="number"
              min={0}
              step={1000}
              value={data.totalPoolBudget}
              onChange={(e) =>
                onChange({
                  ...data,
                  totalPoolBudget: Math.max(0, Number(e.target.value) || 0),
                })
              }
              className="w-20 bg-transparent text-right font-mono-num font-semibold focus:outline-none"
            />
          </label>

          <button
            type="button"
            onClick={addVoter}
            disabled={n >= 8}
            className="inline-flex items-center gap-1 rounded-xl border px-2.5 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-40"
            style={{
              backgroundColor: "var(--surface-elevated)",
              borderColor: "var(--border-strong)",
            }}
          >
            <Plus className="w-3.5 h-3.5" />
            Voter
          </button>

          <button
            type="button"
            onClick={addProposal}
            disabled={m >= 8}
            className="inline-flex items-center gap-1 rounded-xl border px-2.5 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-40"
            style={{
              backgroundColor: "var(--surface-elevated)",
              borderColor: "var(--border-strong)",
            }}
          >
            <Plus className="w-3.5 h-3.5" />
            Proposal
          </button>
        </div>
      </div>

      {/* Quadratic Voice Credit Matrix */}
      <div
        className="rounded-2xl border p-4 sm:p-5 space-y-4"
        style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold">
              Quadratic Voice Credit Ballots (100 Credits · Cost = Votes²)
            </h3>
            <p className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
              1 vote costs 1 credit, 2 votes cost 4, 5 votes cost 25, 10 votes
              cost 100. Express deep conviction (+) or strong veto (−) without
              letting mild majorities drown out urgent needs.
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
            Weyl–Posner Quadratic Mechanism
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse min-w-[640px]">
            <thead>
              <tr>
                <th className="text-left pb-2.5 pr-3 w-40 font-medium" style={{ color: "var(--text-muted)" }}>
                  Voter &amp; Credits Left
                </th>
                {data.proposals.map((prop, j) => (
                  <th key={prop.id} className="pb-2.5 px-1.5 text-left">
                    <div className="flex items-center gap-1">
                      <input
                        type="text"
                        value={prop.name}
                        onChange={(e) => {
                          const proposals = data.proposals.map((p, idx) =>
                            idx === j ? { ...p, name: e.target.value } : p
                          );
                          onChange({ ...data, proposals });
                        }}
                        className="w-full rounded-lg border px-2 py-1.5 text-xs font-semibold focus:outline-none"
                        style={{
                          backgroundColor: "var(--bg)",
                          borderColor: "var(--border)",
                        }}
                      />
                      {m > 2 && (
                        <button
                          type="button"
                          onClick={() => removeProposal(j)}
                          className="p-0.5 opacity-40 hover:opacity-100 cursor-pointer"
                          style={{ color: "var(--rose)" }}
                        >
                          <Trash2 className="w-3 h-3" />
                        </button>
                      )}
                    </div>
                  </th>
                ))}
                {blindMode && !allRevealed && (
                  <th className="pb-2.5 pl-2 text-right w-24 font-medium" style={{ color: "var(--text-muted)" }}>
                    Seal
                  </th>
                )}
              </tr>
            </thead>
            <tbody>
              {data.voters.map((voter, i) => {
                const isSealed = blindMode && !allRevealed && Boolean(sealedMap[i]);
                const used = result.voterCreditsUsed[i] ?? 0;
                const remaining = budget - used;

                return (
                  <tr key={`qv-${i}`} className="border-t" style={{ borderColor: "var(--border)" }}>
                    <td className="py-2.5 pr-3">
                      <div className="space-y-1">
                        <div className="flex items-center gap-1">
                          <input
                            type="text"
                            value={voter}
                            onChange={(e) => {
                              const voters = [...data.voters];
                              voters[i] = e.target.value;
                              onChange({ ...data, voters });
                            }}
                            className="w-full rounded-lg border px-2 py-1 text-xs font-semibold focus:outline-none"
                            style={{
                              backgroundColor: "var(--bg)",
                              borderColor: "var(--border)",
                            }}
                          />
                          {n > 2 && (
                            <button
                              type="button"
                              onClick={() => removeVoter(i)}
                              className="p-0.5 opacity-40 hover:opacity-100 cursor-pointer"
                              style={{ color: "var(--rose)" }}
                            >
                              <Trash2 className="w-3 h-3" />
                            </button>
                          )}
                        </div>
                        {!isSealed && (
                          <div className="flex items-center justify-between text-[10px] font-mono-num">
                            <span style={{ color: "var(--text-muted)" }}>
                              Credits left:
                            </span>
                            <span
                              style={{
                                color:
                                  remaining === 0
                                    ? "var(--accent)"
                                    : "var(--emerald)",
                              }}
                            >
                              {remaining} / {budget}
                            </span>
                          </div>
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
                            Ballot Sealed
                          </span>
                          <span className="font-mono-num text-[11px] opacity-80">
                            {sealedMap[i]}
                          </span>
                        </div>
                      </td>
                    ) : (
                      data.proposals.map((prop, j) => {
                        const v = data.votes[i]?.[j] ?? 0;
                        const cost = v * v;
                        const canInc =
                          used - cost + (v + 1) * (v + 1) <= budget;
                        const canDec =
                          used - cost + (v - 1) * (v - 1) <= budget;

                        return (
                          <td key={`${i}-${prop.id}`} className="py-2.5 px-1.5">
                            <div
                              className="rounded-xl border p-1.5 flex items-center justify-between gap-1"
                              style={{
                                backgroundColor: "var(--bg)",
                                borderColor:
                                  v > 0
                                    ? "color-mix(in srgb, var(--emerald) 35%, transparent)"
                                    : v < 0
                                      ? "color-mix(in srgb, var(--rose) 35%, transparent)"
                                      : "var(--border)",
                              }}
                            >
                              <button
                                type="button"
                                onClick={() => adjustVote(i, j, -1)}
                                disabled={!canDec}
                                aria-label={`Decrease vote for ${prop.name}`}
                                className="w-6 h-6 rounded-md flex items-center justify-center border cursor-pointer disabled:opacity-25"
                                style={{
                                  borderColor: "var(--border-strong)",
                                  backgroundColor: "var(--surface)",
                                }}
                              >
                                <Minus className="w-3 h-3" />
                              </button>

                              <div className="text-center leading-tight">
                                <div
                                  className="font-mono-num font-bold text-xs"
                                  style={{
                                    color:
                                      v > 0
                                        ? "var(--emerald)"
                                        : v < 0
                                          ? "var(--rose)"
                                          : "var(--text-muted)",
                                  }}
                                >
                                  {v > 0 ? `+${v}` : v}
                                </div>
                                <div
                                  className="font-mono-num text-[9px]"
                                  style={{ color: "var(--text-subtle)" }}
                                >
                                  {cost} cr
                                </div>
                              </div>

                              <button
                                type="button"
                                onClick={() => adjustVote(i, j, 1)}
                                disabled={!canInc}
                                aria-label={`Increase vote for ${prop.name}`}
                                className="w-6 h-6 rounded-md flex items-center justify-center border cursor-pointer disabled:opacity-25"
                                style={{
                                  borderColor: "var(--border-strong)",
                                  backgroundColor: "var(--surface)",
                                }}
                              >
                                <Plus className="w-3 h-3" />
                              </button>
                            </div>
                          </td>
                        );
                      })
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
            Secret Quadratic Ballots Sealed
          </h3>
          <p className="text-xs max-w-md mx-auto" style={{ color: "var(--text-muted)" }}>
            Once all {n} voters lock their ballots, reveal the intensity-weighted
            collective priority ranking.
          </p>
        </div>
      ) : (
        <div className="space-y-5">
          {/* Majority vs Quadratic Insight Banner */}
          <div
            className="rounded-2xl border p-4 flex items-start gap-3"
            style={{
              backgroundColor: result.majorityDivergence
                ? "var(--accent-soft)"
                : "var(--emerald-soft)",
              borderColor: result.majorityDivergence
                ? "color-mix(in srgb, var(--accent) 40%, transparent)"
                : "color-mix(in srgb, var(--emerald) 35%, transparent)",
            }}
          >
            {result.majorityDivergence ? (
              <Sparkles
                className="w-5 h-5 shrink-0 mt-0.5"
                style={{ color: "var(--accent)" }}
              />
            ) : (
              <Scale
                className="w-5 h-5 shrink-0 mt-0.5"
                style={{ color: "var(--emerald)" }}
              />
            )}
            <div className="text-xs space-y-0.5">
              <div className="font-semibold text-sm">
                {result.majorityDivergence
                  ? "Quadratic Voting Corrected a Majority Blind Spot"
                  : "Collective Intensity Ranking Resolved"}
              </div>
              <p style={{ color: "var(--text-muted)" }}>
                {result.divergenceNote}
              </p>
            </div>
          </div>

          <TheoremBadges theorems={result.theorems} />

          {/* Ranked Proposals + Pool Allocation */}
          <div className="space-y-3">
            {result.proposals.map((p) => {
              const barPct = (Math.abs(p.quadraticScore) / maxAbsScore) * 100;
              const isPos = p.quadraticScore >= 0;
              return (
                <div
                  key={p.id}
                  className="rounded-2xl border p-4 space-y-2.5"
                  style={{
                    backgroundColor: "var(--surface)",
                    borderColor:
                      p.quadraticRank === 1
                        ? "color-mix(in srgb, var(--accent) 45%, transparent)"
                        : "var(--border)",
                  }}
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-0.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className="font-mono-num text-xs font-bold px-2 py-0.5 rounded-md"
                          style={{
                            backgroundColor:
                              p.quadraticRank === 1
                                ? "var(--accent)"
                                : "var(--surface-elevated)",
                            color:
                              p.quadraticRank === 1
                                ? "var(--accent-contrast)"
                                : "var(--text)",
                          }}
                        >
                          #{p.quadraticRank}
                        </span>
                        <h4 className="font-semibold text-sm">{p.name}</h4>
                        {p.rankChanged && (
                          <span
                            className="text-[10px] font-semibold px-2 py-0.5 rounded-md"
                            style={{
                              backgroundColor: "var(--accent-soft)",
                              color: "var(--accent)",
                            }}
                          >
                            Simple Majority Rank: #{p.majorityRank}
                          </span>
                        )}
                      </div>
                      <p className="text-xs" style={{ color: "var(--text-muted)" }}>
                        {p.description}
                      </p>
                    </div>

                    <div className="flex items-center gap-4 text-right">
                      <div>
                        <div
                          className="font-mono-num text-lg font-bold"
                          style={{
                            color: isPos ? "var(--emerald)" : "var(--rose)",
                          }}
                        >
                          {p.quadraticScore > 0
                            ? `+${p.quadraticScore}`
                            : p.quadraticScore}{" "}
                          <span className="text-[11px] font-normal">votes</span>
                        </div>
                        <div className="text-[11px] font-mono-num" style={{ color: "var(--text-muted)" }}>
                          {p.creditsSpent} credits ·{" "}
                          {Math.round(p.polarization * 100)}% polarization
                        </div>
                      </div>

                      {data.totalPoolBudget > 0 && (
                        <div
                          className="rounded-xl border px-3 py-1.5"
                          style={{
                            backgroundColor: "var(--surface-elevated)",
                            borderColor: "var(--border)",
                          }}
                        >
                          <div className="font-mono-num text-sm font-bold" style={{ color: "var(--accent)" }}>
                            {data.currency === "%"
                              ? `${p.allocatedBudget.toFixed(1)}%`
                              : `${data.currency}${Math.round(p.allocatedBudget).toLocaleString("en-US")}`}
                          </div>
                          <div className="text-[10px]" style={{ color: "var(--text-muted)" }}>
                            {p.allocatedPct.toFixed(1)}% of pool
                          </div>
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Intensity Bar */}
                  <div
                    className="h-2 rounded-full overflow-hidden"
                    style={{ backgroundColor: "var(--surface-elevated)" }}
                  >
                    <div
                      className="h-full rounded-full transition-all duration-300"
                      style={{
                        width: `${Math.max(2, barPct)}%`,
                        backgroundColor: isPos ? "var(--emerald)" : "var(--rose)",
                      }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

"use client";

import React from "react";
import {
  Plus,
  Trash2,
  Lock,
  CheckCircle2,
  Sparkles,
  Repeat,
} from "lucide-react";
import { ChoreBalanceInput, ChoreBalanceResult } from "@/lib/engines/types";
import { CHORE_PRESETS } from "@/lib/engines/presets";
import { TheoremBadges } from "../TheoremBadges";
import { EnvyMatrix } from "../EnvyMatrix";

interface ChoreBalanceViewProps {
  data: ChoreBalanceInput;
  result: ChoreBalanceResult;
  onChange: (next: ChoreBalanceInput) => void;
  blindMode: boolean;
  sealedMap: Record<number, string>;
  allRevealed: boolean;
  onSealPerson: (idx: number) => void;
}

const PERSON_COLORS = [
  "var(--accent)",
  "var(--sky)",
  "var(--emerald)",
  "#c084fc",
  "#fb7185",
  "#38bdf8",
];

export function ChoreBalanceView({
  data,
  result,
  onChange,
  blindMode,
  sealedMap,
  allRevealed,
  onSealPerson,
}: ChoreBalanceViewProps) {
  const n = data.people.length;
  const m = data.chores.length;
  const resultsHidden = blindMode && !allRevealed;

  const updatePerson = (idx: number, name: string) => {
    const people = [...data.people];
    people[idx] = name;
    onChange({ ...data, people });
  };

  const updateChore = (idx: number, name: string) => {
    const chores = data.chores.map((c, j) => (j === idx ? { ...c, name } : c));
    onChange({ ...data, chores });
  };

  const updateDread = (pIdx: number, cIdx: number, val: number) => {
    const dread = data.dread.map((row, i) =>
      i === pIdx
        ? row.map((v, j) => (j === cIdx ? Math.max(0, Number.isFinite(val) ? val : 0) : v))
        : row
    );
    onChange({ ...data, dread });
  };

  const addPerson = () => {
    if (n >= 6) return;
    onChange({
      ...data,
      people: [...data.people, `Member ${n + 1}`],
      dread: [...data.dread, new Array(m).fill(15)],
    });
  };

  const removePerson = (idx: number) => {
    if (n <= 2) return;
    onChange({
      ...data,
      people: data.people.filter((_, i) => i !== idx),
      dread: data.dread.filter((_, i) => i !== idx),
    });
  };

  const addChore = () => {
    if (m >= 10) return;
    onChange({
      ...data,
      chores: [
        ...data.chores,
        { id: `ch-${Date.now()}`, name: `Task ${m + 1}` },
      ],
      dread: data.dread.map((row) => [...row, 15]),
    });
  };

  const removeChore = (idx: number) => {
    if (m <= 2) return;
    onChange({
      ...data,
      chores: data.chores.filter((_, j) => j !== idx),
      dread: data.dread.map((row) => row.filter((_, j) => j !== idx)),
    });
  };

  return (
    <div className="space-y-6">
      {/* Presets & Mode Switch */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className="text-[11px] font-semibold uppercase tracking-wider mr-1"
            style={{ color: "var(--text-muted)" }}
          >
            Scenarios:
          </span>
          {CHORE_PRESETS.map((preset) => (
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
          <button
            type="button"
            onClick={() =>
              onChange({ ...data, allowFractional: !data.allowFractional })
            }
            className="inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-semibold cursor-pointer"
            style={{
              backgroundColor: data.allowFractional
                ? "var(--accent-soft)"
                : "var(--surface-elevated)",
              borderColor: data.allowFractional
                ? "color-mix(in srgb, var(--accent) 45%, transparent)"
                : "var(--border-strong)",
              color: data.allowFractional ? "var(--accent)" : "var(--text)",
            }}
          >
            <Repeat className="w-3.5 h-3.5" />
            {data.allowFractional
              ? "Rotational Splits: ON (Exact 0% Envy)"
              : "Whole Tasks Only (EF1 Mode)"}
          </button>

          <button
            type="button"
            onClick={addPerson}
            disabled={n >= 6}
            className="inline-flex items-center gap-1 rounded-xl border px-2.5 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-40"
            style={{
              backgroundColor: "var(--surface-elevated)",
              borderColor: "var(--border-strong)",
            }}
          >
            <Plus className="w-3.5 h-3.5" />
            Person
          </button>

          <button
            type="button"
            onClick={addChore}
            disabled={m >= 10}
            className="inline-flex items-center gap-1 rounded-xl border px-2.5 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-40"
            style={{
              backgroundColor: "var(--surface-elevated)",
              borderColor: "var(--border-strong)",
            }}
          >
            <Plus className="w-3.5 h-3.5" />
            Chore
          </button>
        </div>
      </div>

      {/* Dread Matrix Input */}
      <div
        className="rounded-2xl border p-4 sm:p-5 space-y-4"
        style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold">
              Rate How Much You Dread Each Task (Higher = Dislike More)
            </h3>
            <p className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
              Points auto-normalize to 100% per person. Because people hate
              different tasks, everyone finishes with strictly LESS perceived
              effort than an equal split.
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
            {n === 2 ? "Dual Adjusted Winner" : "Minimax Burden Balancer"}
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse min-w-[600px]">
            <thead>
              <tr>
                <th className="text-left pb-2.5 pr-3 w-36 font-medium" style={{ color: "var(--text-muted)" }}>
                  Person
                </th>
                {data.chores.map((ch, j) => (
                  <th key={ch.id} className="pb-2.5 px-1 text-left">
                    <div className="flex items-center gap-1">
                      <input
                        type="text"
                        value={ch.name}
                        onChange={(e) => updateChore(j, e.target.value)}
                        className="w-full rounded-lg border px-2 py-1.5 text-xs font-semibold focus:outline-none"
                        style={{
                          backgroundColor: "var(--bg)",
                          borderColor: "var(--border)",
                        }}
                      />
                      {m > 2 && (
                        <button
                          type="button"
                          onClick={() => removeChore(j)}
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
              {data.people.map((person, i) => {
                const isSealed = blindMode && !allRevealed && Boolean(sealedMap[i]);
                return (
                  <tr key={`cp-${i}`} className="border-t" style={{ borderColor: "var(--border)" }}>
                    <td className="py-2.5 pr-3">
                      <div className="flex items-center gap-1.5">
                        <span
                          className="w-2.5 h-2.5 rounded-full shrink-0"
                          style={{
                            backgroundColor:
                              PERSON_COLORS[i % PERSON_COLORS.length],
                          }}
                        />
                        <input
                          type="text"
                          value={person}
                          onChange={(e) => updatePerson(i, e.target.value)}
                          className="w-full rounded-lg border px-2 py-1.5 text-xs font-semibold focus:outline-none"
                          style={{
                            backgroundColor: "var(--bg)",
                            borderColor: "var(--border)",
                          }}
                        />
                        {n > 2 && (
                          <button
                            type="button"
                            onClick={() => removePerson(i)}
                            className="p-0.5 opacity-40 hover:opacity-100 cursor-pointer"
                            style={{ color: "var(--rose)" }}
                          >
                            <Trash2 className="w-3 h-3" />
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
                            Dread Ratings Sealed
                          </span>
                          <span className="font-mono-num text-[11px] opacity-80">
                            {sealedMap[i]}
                          </span>
                        </div>
                      </td>
                    ) : (
                      data.chores.map((ch, j) => (
                        <td key={`${i}-${ch.id}`} className="py-2.5 px-1">
                          <input
                            type="number"
                            min={0}
                            max={100}
                            value={data.dread[i]?.[j] ?? 0}
                            onChange={(e) => updateDread(i, j, Number(e.target.value))}
                            className="w-full rounded-lg border px-2 py-1.5 text-right font-mono-num text-xs focus:outline-none"
                            style={{
                              backgroundColor: "var(--bg)",
                              borderColor: "var(--border)",
                            }}
                          />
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
            Chore Preferences Sealed
          </h3>
          <p className="text-xs max-w-md mx-auto" style={{ color: "var(--text-muted)" }}>
            Seal every member&apos;s dread ratings above before revealing the
            optimal burden-minimizing chore split.
          </p>
        </div>
      ) : (
        <div className="space-y-5">
          {/* Pain Saved Highlight */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {result.outcomes.map((o, idx) => (
              <div
                key={o.personIndex}
                className="rounded-2xl border p-4 space-y-2.5"
                style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-sm flex items-center gap-2">
                    <span
                      className="w-2.5 h-2.5 rounded-full"
                      style={{
                        backgroundColor:
                          PERSON_COLORS[idx % PERSON_COLORS.length],
                      }}
                    />
                    {o.person}
                  </span>
                  <span
                    className="font-mono-num text-xs font-semibold px-2 py-0.5 rounded-md"
                    style={{
                      backgroundColor:
                        o.painSavedPct >= 0
                          ? "var(--emerald-soft)"
                          : "var(--rose-soft)",
                      color:
                        o.painSavedPct >= 0 ? "var(--emerald)" : "var(--rose)",
                    }}
                  >
                    <Sparkles className="w-3 h-3 inline mr-1" />
                    {o.painSavedPct >= 0
                      ? `${o.painSavedPct.toFixed(1)}% pain saved`
                      : `+${Math.abs(o.painSavedPct).toFixed(1)}% above avg`}
                  </span>
                </div>

                {/* Equal baseline vs actual burden bar */}
                <div className="space-y-1">
                  <div className="flex justify-between text-[11px]" style={{ color: "var(--text-muted)" }}>
                    <span>Your Perceived Effort</span>
                    <span className="font-mono-num font-bold" style={{ color: "var(--text)" }}>
                      {o.burdenPct.toFixed(1)}%{" "}
                      <span className="font-normal opacity-75">
                        (vs {o.equalBaselinePct.toFixed(1)}% equal split)
                      </span>
                    </span>
                  </div>
                  <div
                    className="relative h-2.5 rounded-full overflow-hidden"
                    style={{ backgroundColor: "var(--surface-elevated)" }}
                  >
                    <div
                      className="h-full rounded-full transition-all duration-300"
                      style={{
                        width: `${Math.min(100, o.burdenPct)}%`,
                        backgroundColor:
                          PERSON_COLORS[idx % PERSON_COLORS.length],
                      }}
                    />
                    {/* Equal split vertical marker */}
                    <div
                      title={`Naive Equal Split: ${o.equalBaselinePct.toFixed(1)}%`}
                      className="absolute top-0 bottom-0 w-0.5"
                      style={{
                        left: `${o.equalBaselinePct}%`,
                        backgroundColor: "var(--text)",
                        opacity: 0.7,
                      }}
                    />
                  </div>
                </div>

                <div className="flex flex-wrap gap-1.5 pt-1">
                  {o.assignedChores.map((ch, k) => (
                    <span
                      key={k}
                      className="rounded-lg border px-2 py-1 text-[11px] font-medium"
                      style={{
                        backgroundColor: "var(--surface-elevated)",
                        borderColor: "var(--border)",
                      }}
                    >
                      {ch.name}
                      {ch.share < 0.99 && (
                        <span
                          className="ml-1 font-mono-num font-semibold"
                          style={{ color: "var(--accent)" }}
                        >
                          {Math.round(ch.share * 100)}%
                        </span>
                      )}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>

          <TheoremBadges theorems={result.theorems} />

          {/* Visual Chore Schedule Breakdown */}
          <div
            className="rounded-2xl border p-4 sm:p-5 space-y-3"
            style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
          >
            <h3 className="text-sm font-semibold">
              Task Ownership &amp; Rotation Schedule
            </h3>
            <div className="space-y-2">
              {result.rows.map((row) => (
                <div
                  key={row.choreId}
                  className="rounded-xl border px-3.5 py-2.5 space-y-1.5"
                  style={{
                    backgroundColor: "var(--surface-elevated)",
                    borderColor: row.isSplit
                      ? "color-mix(in srgb, var(--accent) 40%, transparent)"
                      : "var(--border)",
                  }}
                >
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="font-semibold">{row.choreName}</span>
                    <div className="flex flex-wrap items-center gap-2 font-mono-num text-[11px]">
                      {row.shares.map((sh, pIdx) =>
                        sh > 0.005 ? (
                          <span
                            key={pIdx}
                            className="inline-flex items-center gap-1"
                          >
                            <span
                              className="w-2 h-2 rounded-full"
                              style={{
                                backgroundColor:
                                  PERSON_COLORS[pIdx % PERSON_COLORS.length],
                              }}
                            />
                            {data.people[pIdx]} ({Math.round(sh * 100)}%)
                          </span>
                        ) : null
                      )}
                    </div>
                  </div>
                  <div
                    className="h-2 rounded-full overflow-hidden flex"
                    style={{ backgroundColor: "var(--bg)" }}
                  >
                    {row.shares.map((sh, pIdx) =>
                      sh > 0.005 ? (
                        <div
                          key={pIdx}
                          style={{
                            width: `${sh * 100}%`,
                            backgroundColor:
                              PERSON_COLORS[pIdx % PERSON_COLORS.length],
                            transition: "width 0.3s ease",
                          }}
                        />
                      ) : null
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <EnvyMatrix data={result.envyMatrix} />
        </div>
      )}
    </div>
  );
}

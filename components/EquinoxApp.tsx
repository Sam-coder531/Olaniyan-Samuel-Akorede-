"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Home,
  Scale,
  Landmark,
  Repeat,
  Vote,
  Sun,
  Moon,
  ShieldCheck,
  Sparkles,
  Globe2,
} from "lucide-react";
import {
  AdjustedWinnerInput,
  ChoreBalanceInput,
  EngineId,
  KnasterInput,
  QuadraticConsensusInput,
  RentHarmonyInput,
} from "@/lib/engines/types";
import {
  ASSETS_PRESETS,
  CHORE_PRESETS,
  CONSENSUS_PRESETS,
  KNASTER_PRESETS,
  RENT_PRESETS,
} from "@/lib/engines/presets";
import { solveRentHarmony } from "@/lib/engines/rentHarmony";
import { solveAdjustedWinner } from "@/lib/engines/adjustedWinner";
import { solveKnasterEstate } from "@/lib/engines/knasterEstate";
import { solveChoreBalance } from "@/lib/engines/choreBalance";
import { solveQuadraticConsensus } from "@/lib/engines/quadraticConsensus";
import {
  AccordCertificate,
  commitPrivateValuation,
  decodeStateFromHash,
  mintAccordCertificate,
  parseHashDescriptor,
  SharedStateEnvelope,
} from "@/lib/crypto/accord";
import {
  createMultiplayerRoom,
  EquinoxRoomRecord,
  fetchMultiplayerRoom,
  fetchRegistryFeed,
  submitRoomSeal,
  subscribeToRoom,
} from "@/lib/supabase/client";
import { EquinoxOrrery } from "./EquinoxOrrery";
import { PrivacyBanner } from "./PrivacyBanner";
import { AccordModal } from "./AccordModal";
import { DecryptHashModal, ShareLinkModal } from "./ShareLinkModal";
import { LiveRoomModal } from "./LiveRoomModal";
import { LiveRoomBar } from "./LiveRoomBar";
import { RentHarmonyView } from "./engines/RentHarmonyView";
import { AdjustedWinnerView } from "./engines/AdjustedWinnerView";
import { KnasterEstateView } from "./engines/KnasterEstateView";
import { ChoreBalanceView } from "./engines/ChoreBalanceView";
import { QuadraticConsensusView } from "./engines/QuadraticConsensusView";

const ENGINES: {
  id: EngineId;
  label: string;
  shortDesc: string;
  theorem: string;
  icon: React.ComponentType<{ className?: string }>;
}[] = [
  {
    id: "rent",
    label: "Rent Harmony",
    shortDesc: "Roommates & shared spaces",
    theorem: "Maximin Envy-Free",
    icon: Home,
  },
  {
    id: "assets",
    label: "Asset Split",
    shortDesc: "Founders, equity & divorce",
    theorem: "Adjusted Winner",
    icon: Scale,
  },
  {
    id: "inheritance",
    label: "Estate & Buyout",
    shortDesc: "Indivisible assets + cash",
    theorem: "Knaster Sealed-Bid",
    icon: Landmark,
  },
  {
    id: "chores",
    label: "Chore Balance",
    shortDesc: "Home & team duties",
    theorem: "Burden Minimax",
    icon: Repeat,
  },
  {
    id: "consensus",
    label: "Quadratic Vote",
    shortDesc: "Group priorities & grants",
    theorem: "Weyl–Posner v²",
    icon: Vote,
  },
];

export function EquinoxApp() {
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [activeEngine, setActiveEngine] = useState<EngineId>("rent");

  // Engine States
  const [rentData, setRentData] = useState<RentHarmonyInput>(RENT_PRESETS[0].data);
  const [assetsData, setAssetsData] = useState<AdjustedWinnerInput>(ASSETS_PRESETS[0].data);
  const [knasterData, setKnasterData] = useState<KnasterInput>(KNASTER_PRESETS[0].data);
  const [choreData, setChoreData] = useState<ChoreBalanceInput>(CHORE_PRESETS[0].data);
  const [consensusData, setConsensusData] = useState<QuadraticConsensusInput>(
    CONSENSUS_PRESETS[0].data
  );

  // Privacy / Blind Curtain state
  const [blindMode, setBlindMode] = useState(false);
  const [sealedMap, setSealedMap] = useState<Record<number, string>>({});
  const [allRevealed, setAllRevealed] = useState(false);

  // Supabase Multiplayer Room & Global Registry state
  const [liveRoom, setLiveRoom] = useState<EquinoxRoomRecord | null>(null);
  const [liveRoomModalOpen, setLiveRoomModalOpen] = useState(false);
  const [registryCount, setRegistryCount] = useState<number | null>(null);

  // Modals
  const [shareOpen, setShareOpen] = useState(false);
  const [accordOpen, setAccordOpen] = useState(false);
  const [accordInitialTab, setAccordInitialTab] = useState<
    "certificate" | "verify" | "registry"
  >("certificate");
  const [accordLookupCode, setAccordLookupCode] = useState<string | undefined>(
    undefined
  );
  const [certificate, setCertificate] = useState<AccordCertificate | null>(null);
  const [decryptOpen, setDecryptOpen] = useState(false);
  const [decryptError, setDecryptError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 4800);
  }, []);

  // Compute exact solutions live
  const rentResult = useMemo(() => solveRentHarmony(rentData), [rentData]);
  const assetsResult = useMemo(() => solveAdjustedWinner(assetsData), [assetsData]);
  const knasterResult = useMemo(() => solveKnasterEstate(knasterData), [knasterData]);
  const choreResult = useMemo(() => solveChoreBalance(choreData), [choreData]);
  const consensusResult = useMemo(
    () => solveQuadraticConsensus(consensusData),
    [consensusData]
  );

  // Theme sync
  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  // Fetch initial Supabase Registry count
  const refreshRegistryCount = useCallback(() => {
    fetchRegistryFeed(1)
      .then(({ totalCount }) => setRegistryCount(totalCount))
      .catch(() => {});
  }, []);

  useEffect(() => {
    refreshRegistryCount();
  }, [refreshRegistryCount]);

  // Hydrate engine state from a Supabase room record
  const hydrateFromRoom = useCallback((room: EquinoxRoomRecord) => {
    setLiveRoom(room);
    setActiveEngine(room.engine);
    setBlindMode(true);

    const nextSealed: Record<number, string> = {};
    for (const [k, entry] of Object.entries(room.submissions || {})) {
      nextSealed[Number(k)] = entry.commitment;
    }
    setSealedMap(nextSealed);

    const isResolved = room.status === "resolved";
    setAllRevealed(isResolved);

    // Apply base config + merge revealed submissions once resolved
    if (room.engine === "rent") {
      const base = room.config as RentHarmonyInput;
      if (isResolved) {
        const valuations = base.people.map((_, i) => {
          const sub = room.submissions?.[String(i)];
          return sub?.values?.length === base.rooms.length
            ? sub.values
            : base.valuations[i];
        });
        setRentData({ ...base, valuations });
      } else {
        setRentData((prev) =>
          prev.people.join("|") === base.people.join("|") &&
          prev.rooms.join("|") === base.rooms.join("|")
            ? prev
            : base
        );
      }
    } else if (room.engine === "assets") {
      const base = room.config as AdjustedWinnerInput;
      if (isResolved) {
        const subA = room.submissions?.["0"]?.values;
        const subB = room.submissions?.["1"]?.values;
        const items = base.items.map((it, idx) => ({
          ...it,
          a: subA?.[idx] ?? it.a,
          b: subB?.[idx] ?? it.b,
        }));
        setAssetsData({ ...base, items });
      } else {
        setAssetsData((prev) =>
          prev.partyA === base.partyA &&
          prev.partyB === base.partyB &&
          prev.items.length === base.items.length
            ? prev
            : base
        );
      }
    } else if (room.engine === "inheritance") {
      const base = room.config as KnasterInput;
      if (isResolved) {
        const bids = base.people.map((_, i) => {
          const sub = room.submissions?.[String(i)];
          return sub?.values?.length === base.items.length
            ? sub.values
            : base.bids[i];
        });
        setKnasterData({ ...base, bids });
      } else {
        setKnasterData((prev) =>
          prev.people.join("|") === base.people.join("|") &&
          prev.items.join("|") === base.items.join("|")
            ? prev
            : base
        );
      }
    } else if (room.engine === "chores") {
      const base = room.config as ChoreBalanceInput;
      if (isResolved) {
        const dread = base.people.map((_, i) => {
          const sub = room.submissions?.[String(i)];
          return sub?.values?.length === base.chores.length
            ? sub.values
            : base.dread[i];
        });
        setChoreData({ ...base, dread });
      } else {
        setChoreData((prev) =>
          prev.people.join("|") === base.people.join("|") &&
          prev.chores.length === base.chores.length
            ? prev
            : base
        );
      }
    } else if (room.engine === "consensus") {
      const base = room.config as QuadraticConsensusInput;
      if (isResolved) {
        const votes = base.voters.map((_, i) => {
          const sub = room.submissions?.[String(i)];
          return sub?.values?.length === base.proposals.length
            ? sub.values
            : base.votes[i];
        });
        setConsensusData({ ...base, votes });
      } else {
        setConsensusData((prev) =>
          prev.voters.join("|") === base.voters.join("|") &&
          prev.proposals.length === base.proposals.length
            ? prev
            : base
        );
      }
    }
  }, []);

  // Subscribe to Supabase Realtime whenever a live room is active
  useEffect(() => {
    if (!liveRoom?.code) return;
    const unsubscribe = subscribeToRoom(liveRoom.code, (updated) => {
      hydrateFromRoom(updated);
      if (updated.status === "resolved") {
        showToast(
          `Room ${updated.code} resolved! All sealed valuations unlocked simultaneously.`
        );
      }
    });
    return unsubscribe;
  }, [liveRoom?.code, hydrateFromRoom, showToast]);

  const applyEnvelope = useCallback(
    (env: SharedStateEnvelope) => {
      if (!env || env.v !== 1) return;
      setLiveRoom(null);
      setActiveEngine(env.engine);
      if (env.engine === "rent") setRentData(env.state as RentHarmonyInput);
      if (env.engine === "assets") setAssetsData(env.state as AdjustedWinnerInput);
      if (env.engine === "inheritance") setKnasterData(env.state as KnasterInput);
      if (env.engine === "chores") setChoreData(env.state as ChoreBalanceInput);
      if (env.engine === "consensus")
        setConsensusData(env.state as QuadraticConsensusInput);
      if (env.blindMode) {
        setBlindMode(true);
        const nextSealed: Record<number, string> = {};
        for (const idx of env.sealedIndices || []) {
          nextSealed[idx] = "commit-link-sealed";
        }
        setSealedMap(nextSealed);
        setAllRevealed(false);
      }
      showToast("Loaded zero-server EQUINOX accord from URL fragment.");
    },
    [showToast]
  );

  // Detect URL hash (#accord=...) OR query params (?room=EQX-... / ?accord=ACC-...) on load
  useEffect(() => {
    if (typeof window === "undefined") return;

    const params = new URLSearchParams(window.location.search);
    const roomCode = params.get("room");
    const accordCode = params.get("accord");

    if (roomCode) {
      fetchMultiplayerRoom(roomCode)
        .then((rm) => {
          if (rm) {
            hydrateFromRoom(rm);
            showToast(`Joined Supabase Realtime Room ${rm.code}.`);
          } else {
            showToast(`Room "${roomCode}" not found.`);
          }
        })
        .catch(() => {});
      return;
    }

    if (accordCode) {
      setAccordLookupCode(accordCode);
      setAccordInitialTab("registry");
      setAccordOpen(true);
      return;
    }

    const desc = parseHashDescriptor(window.location.hash);
    if (desc.mode === "plain") {
      decodeStateFromHash(window.location.hash)
        .then(applyEnvelope)
        .catch(() => {});
    } else if (desc.mode === "enc") {
      setDecryptOpen(true);
    }
  }, [applyEnvelope, hydrateFromRoom, showToast]);

  const handleDecryptHash = async (passphrase: string) => {
    try {
      setDecryptError(null);
      const env = await decodeStateFromHash(window.location.hash, passphrase);
      applyEnvelope(env);
      setDecryptOpen(false);
    } catch (err) {
      setDecryptError(
        err instanceof Error ? err.message : "Failed to decrypt accord."
      );
    }
  };

  const handleSwitchEngine = (next: EngineId) => {
    if (liveRoom) {
      setLiveRoom(null);
    }
    setActiveEngine(next);
    setSealedMap({});
    setAllRevealed(false);
  };

  const handleToggleBlindMode = () => {
    if (liveRoom) return;
    setBlindMode((prev) => {
      setSealedMap({});
      setAllRevealed(false);
      return !prev;
    });
  };

  const currentParticipants = useMemo(() => {
    switch (activeEngine) {
      case "rent":
        return rentData.people;
      case "assets":
        return [assetsData.partyA, assetsData.partyB];
      case "inheritance":
        return knasterData.people;
      case "chores":
        return choreData.people;
      case "consensus":
        return consensusData.voters;
    }
  }, [activeEngine, rentData, assetsData, knasterData, choreData, consensusData]);

  const currentEngineLabel =
    ENGINES.find((e) => e.id === activeEngine)?.label || "EQUINOX";

  const handleCreateLiveRoom = async (title: string) => {
    // Strip actual numbers to neutral starting template so nobody inherits someone else's secret numbers
    let config: unknown;
    if (activeEngine === "rent") {
      const avg = Math.round(rentData.totalRent / Math.max(1, rentData.rooms.length));
      config = {
        ...rentData,
        valuations: rentData.people.map(() =>
          rentData.rooms.map(() => avg)
        ),
      };
    } else if (activeEngine === "assets") {
      const eq = Math.round(100 / Math.max(1, assetsData.items.length));
      config = {
        ...assetsData,
        items: assetsData.items.map((it) => ({ ...it, a: eq, b: eq })),
      };
    } else if (activeEngine === "inheritance") {
      config = {
        ...knasterData,
        bids: knasterData.people.map(() => knasterData.items.map(() => 0)),
      };
    } else if (activeEngine === "chores") {
      config = {
        ...choreData,
        dread: choreData.people.map(() => choreData.chores.map(() => 10)),
      };
    } else {
      config = {
        ...consensusData,
        votes: consensusData.voters.map(() =>
          consensusData.proposals.map(() => 0)
        ),
      };
    }

    const created = await createMultiplayerRoom({
      engine: activeEngine,
      title,
      config,
      participantCount: currentParticipants.length,
    });
    hydrateFromRoom(created);
    showToast(
      `Live Supabase Room ${created.code} created! Share the invite link with everyone.`
    );
  };

  const handleJoinLiveRoom = async (code: string) => {
    const found = await fetchMultiplayerRoom(code);
    if (!found) {
      throw new Error(`No live room found with code "${code}".`);
    }
    hydrateFromRoom(found);
    showToast(`Connected to Live Room ${found.code}.`);
  };

  const handleSealPerson = async (idx: number) => {
    let name = `Participant ${idx + 1}`;
    let values: number[] = [];
    if (activeEngine === "rent") {
      name = rentData.people[idx] || name;
      values = rentData.valuations[idx] || [];
    } else if (activeEngine === "assets") {
      name = idx === 0 ? assetsData.partyA : assetsData.partyB;
      values = assetsData.items.map((it) => (idx === 0 ? it.a : it.b));
    } else if (activeEngine === "inheritance") {
      name = knasterData.people[idx] || name;
      values = knasterData.bids[idx] || [];
    } else if (activeEngine === "chores") {
      name = choreData.people[idx] || name;
      values = choreData.dread[idx] || [];
    } else if (activeEngine === "consensus") {
      name = consensusData.voters[idx] || name;
      values = consensusData.votes[idx] || [];
    }
    const { commitment } = await commitPrivateValuation(name, values);

    if (liveRoom) {
      try {
        const updated = await submitRoomSeal({
          code: liveRoom.code,
          participantIdx: idx,
          values,
          commitment,
        });
        hydrateFromRoom(updated);
        showToast(
          updated.status === "resolved"
            ? `Final seal received! Room ${updated.code} is now resolved.`
            : `${name}'s sealed valuation synced to Supabase Room ${updated.code}.`
        );
      } catch (err) {
        showToast(
          err instanceof Error ? err.message : "Failed to submit seal to Supabase."
        );
      }
      return;
    }

    setSealedMap((prev) => ({ ...prev, [idx]: commitment }));
  };

  const currentEnvelope: SharedStateEnvelope = useMemo(() => {
    const stateMap: Record<EngineId, unknown> = {
      rent: rentData,
      assets: assetsData,
      inheritance: knasterData,
      chores: choreData,
      consensus: consensusData,
    };
    return {
      v: 1,
      engine: activeEngine,
      state: stateMap[activeEngine],
      blindMode,
      sealedIndices: Object.keys(sealedMap).map(Number),
    };
  }, [
    activeEngine,
    rentData,
    assetsData,
    knasterData,
    choreData,
    consensusData,
    blindMode,
    sealedMap,
  ]);

  const handleMintAccord = async () => {
    let title = "";
    let participants: string[] = [];
    let summaryLines: string[] = [];
    let theorems: { label: string; passed: boolean; detail: string }[] = [];
    let payload: unknown = null;

    if (activeEngine === "rent") {
      title = `Envy-Free Rent Harmony (${rentData.currency}${rentData.totalRent.toLocaleString("en-US")}/mo)`;
      participants = rentData.people;
      summaryLines = rentResult.assignments.map(
        (a) =>
          `${a.person} → ${a.room}: pays ${rentData.currency}${Math.round(a.fairRent).toLocaleString("en-US")}/mo (surplus ${a.surplus >= 0 ? "+" : ""}${rentData.currency}${Math.round(a.surplus)})`
      );
      theorems = rentResult.theorems;
      payload = { input: rentData, assignments: rentResult.assignments };
    } else if (activeEngine === "assets") {
      title = `Adjusted Winner Asset Split (${assetsData.partyA} & ${assetsData.partyB})`;
      participants = [assetsData.partyA, assetsData.partyB];
      summaryLines = [
        `Equitable Realized Value: ${assetsData.partyA} ${assetsResult.totalA.toFixed(1)}% · ${assetsData.partyB} ${assetsResult.totalB.toFixed(1)}% (+${assetsResult.surplusOverEqual.toFixed(1)}% surplus over 50/50)`,
        ...assetsResult.allocations.map((a) => {
          const pA = Math.round(a.shareA * 100);
          return pA === 100
            ? `${a.name} → ${assetsData.partyA} (100%)`
            : pA === 0
              ? `${a.name} → ${assetsData.partyB} (100%)`
              : `${a.name} → Split: ${assetsData.partyA} ${pA}% / ${assetsData.partyB} ${100 - pA}%`;
        }),
      ];
      theorems = assetsResult.theorems;
      payload = { input: assetsData, allocations: assetsResult.allocations };
    } else if (activeEngine === "inheritance") {
      title = `Knaster Sealed-Bid Estate Settlement`;
      participants = knasterData.people;
      summaryLines = [
        ...knasterResult.outcomes.map(
          (o) =>
            `${o.person}: wins [${o.itemsWon.map((x) => x.item).join(", ") || "Cash Only"}], ${o.netCash >= 0 ? "receives" : "pays"} ${knasterData.currency}${Math.round(Math.abs(o.netCash)).toLocaleString("en-US")} (includes +${knasterData.currency}${Math.round(o.surplusBonus).toLocaleString("en-US")} bonus)`
        ),
        ...knasterResult.transfers.map(
          (t) =>
            `Transfer: ${t.from} → ${t.to}: ${knasterData.currency}${Math.round(t.amount).toLocaleString("en-US")}`
        ),
      ];
      theorems = knasterResult.theorems;
      payload = {
        input: knasterData,
        outcomes: knasterResult.outcomes,
        transfers: knasterResult.transfers,
      };
    } else if (activeEngine === "chores") {
      title = `Envy-Free Chore & Duty Schedule`;
      participants = choreData.people;
      summaryLines = choreResult.outcomes.map(
        (o) =>
          `${o.person} (${o.burdenPct.toFixed(1)}% effort, ${o.painSavedPct.toFixed(1)}% saved): ${o.assignedChores
            .map((c) => (c.share < 0.99 ? `${c.name} (${Math.round(c.share * 100)}%)` : c.name))
            .join(", ")}`
      );
      theorems = choreResult.theorems;
      payload = { input: choreData, rows: choreResult.rows };
    } else {
      title = `Quadratic Voting Consensus Resolution`;
      participants = consensusData.voters;
      summaryLines = consensusResult.proposals.map(
        (p) =>
          `#${p.quadraticRank} ${p.name}: ${p.quadraticScore > 0 ? "+" : ""}${p.quadraticScore} net votes (${p.allocatedPct.toFixed(1)}% pool share)`
      );
      theorems = consensusResult.theorems;
      payload = { input: consensusData, proposals: consensusResult.proposals };
    }

    const cert = await mintAccordCertificate({
      engine: activeEngine,
      title,
      participants,
      summaryLines,
      theorems,
      payload,
    });
    setCertificate(cert);
    setAccordLookupCode(undefined);
    setAccordInitialTab("certificate");
    setAccordOpen(true);
  };

  const handleOpenRegistry = () => {
    setAccordLookupCode(undefined);
    setAccordInitialTab("registry");
    setAccordOpen(true);
  };

  const isBalanced = useMemo(() => {
    if (activeEngine === "rent") return rentResult.maxEnvy < 1e-5;
    if (activeEngine === "assets") return assetsResult.theorems.every((t) => t.passed);
    if (activeEngine === "inheritance") return knasterResult.totalSurplus >= 0;
    if (activeEngine === "chores") return choreResult.maxEnvy <= 0.1;
    return true;
  }, [activeEngine, rentResult, assetsResult, knasterResult, choreResult]);

  return (
    <div className="min-h-screen observatory-grid flex flex-col">
      {/* Top Navigation Header */}
      <header
        className="border-b sticky top-0 z-30 no-print"
        style={{
          backgroundColor: "color-mix(in srgb, var(--bg) 86%, transparent)",
          backdropFilter: "blur(12px)",
          borderColor: "var(--border)",
        }}
      >
        <div className="max-w-6xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <EquinoxOrrery balanced={isBalanced} size={38} />
            <div>
              <div className="flex items-center gap-2">
                <span className="font-display text-lg sm:text-xl font-bold tracking-tight">
                  EQUINOX
                </span>
                <span
                  className="text-[10px] font-mono-num uppercase tracking-widest px-2 py-0.5 rounded-full border hidden sm:inline-block"
                  style={{
                    borderColor: "color-mix(in srgb, var(--accent) 40%, transparent)",
                    color: "var(--accent)",
                    backgroundColor: "var(--accent-soft)",
                  }}
                >
                  Universal Fairness Engine
                </span>
              </div>
              <p
                className="text-[11px] hidden sm:block"
                style={{ color: "var(--text-muted)" }}
              >
                Local math + Supabase Realtime rooms &amp; immutable SHA-256 Registry
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleOpenRegistry}
              className="inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium cursor-pointer hover:opacity-90"
              style={{
                borderColor: "var(--border-strong)",
                backgroundColor: "var(--surface)",
              }}
            >
              <Globe2 className="w-3.5 h-3.5" style={{ color: "var(--emerald)" }} />
              <span className="hidden sm:inline">Registry</span>
              {registryCount !== null && (
                <span
                  className="font-mono-num text-[11px] px-1.5 py-0.2 rounded"
                  style={{
                    backgroundColor: "var(--emerald-soft)",
                    color: "var(--emerald)",
                  }}
                >
                  {registryCount}
                </span>
              )}
            </button>

            <button
              type="button"
              onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
              aria-label="Toggle color theme"
              className="p-2 rounded-xl border cursor-pointer transition-colors"
              style={{
                borderColor: "var(--border-strong)",
                backgroundColor: "var(--surface)",
                color: "var(--text)",
              }}
            >
              {theme === "dark" ? (
                <Sun className="w-4 h-4" style={{ color: "var(--accent)" }} />
              ) : (
                <Moon className="w-4 h-4" />
              )}
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 py-7 sm:py-9 space-y-6">
        {toast && (
          <div
            className="rounded-xl border px-4 py-2.5 text-xs flex items-center gap-2 no-print"
            style={{
              backgroundColor: "var(--emerald-soft)",
              borderColor: "color-mix(in srgb, var(--emerald) 40%, transparent)",
              color: "var(--emerald)",
            }}
          >
            <ShieldCheck className="w-4 h-4 shrink-0" />
            <span>{toast}</span>
          </div>
        )}

        {/* Poised Hero Intro */}
        <section className="flex flex-col md:flex-row md:items-end justify-between gap-4 pb-1 no-print">
          <div className="space-y-2 max-w-2xl">
            <div
              className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.18em]"
              style={{ color: "var(--accent)" }}
            >
              <Sparkles className="w-3.5 h-3.5" />
              Provably Envy-Free · Realtime Multiplayer · Immutable Proofs
            </div>
            <h1 className="font-display text-3xl sm:text-4xl lg:text-[42px] font-semibold leading-[1.12]">
              End unfairness in human agreements —{" "}
              <span style={{ color: "var(--accent)" }}>mathematically.</span>
            </h1>
            <p
              className="text-sm leading-relaxed"
              style={{ color: "var(--text-muted)" }}
            >
              Split rent, startup equity, inheritances, household chores, or
              community budgets with peer-reviewed mechanism design. Negotiate
              locally or across devices in a live{" "}
              <strong style={{ color: "var(--text)" }}>Supabase Realtime</strong>{" "}
              sealed room, then anchor a tamper-evident SHA-256 Accord forever.
            </p>
          </div>
        </section>

        {/* 5-Engine Selector Bar */}
        <nav
          aria-label="Fairness Engines"
          className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2.5 no-print"
        >
          {ENGINES.map((eng) => {
            const Icon = eng.icon;
            const active = activeEngine === eng.id;
            return (
              <button
                key={eng.id}
                type="button"
                onClick={() => handleSwitchEngine(eng.id)}
                className="text-left rounded-2xl border p-3.5 transition-all cursor-pointer"
                style={{
                  backgroundColor: active
                    ? "var(--surface-elevated)"
                    : "var(--surface)",
                  borderColor: active ? "var(--accent)" : "var(--border)",
                  boxShadow: active ? "0 0 0 1px var(--accent)" : "none",
                }}
              >
                <div className="flex items-center justify-between gap-2">
                  <Icon className="w-4 h-4 shrink-0" />
                  <span
                    className="text-[10px] font-mono-num px-1.5 py-0.5 rounded"
                    style={{
                      backgroundColor: active
                        ? "var(--accent-soft)"
                        : "var(--bg)",
                      color: active ? "var(--accent)" : "var(--text-muted)",
                    }}
                  >
                    {eng.theorem}
                  </span>
                </div>
                <div
                  className="font-semibold text-sm mt-2"
                  style={{ color: active ? "var(--accent)" : "var(--text)" }}
                >
                  {eng.label}
                </div>
                <div
                  className="text-[11px] mt-0.5 truncate"
                  style={{ color: "var(--text-muted)" }}
                >
                  {eng.shortDesc}
                </div>
              </button>
            );
          })}
        </nav>

        {/* Live Supabase Multiplayer Room Banner (when connected) */}
        {liveRoom && (
          <LiveRoomBar
            room={liveRoom}
            participantNames={currentParticipants}
            onRefresh={async () => {
              const latest = await fetchMultiplayerRoom(liveRoom.code);
              if (latest) hydrateFromRoom(latest);
            }}
            onLeave={() => {
              setLiveRoom(null);
              setBlindMode(false);
              setSealedMap({});
              setAllRevealed(false);
              if (typeof window !== "undefined" && window.location.search) {
                window.history.replaceState({}, "", window.location.pathname);
              }
            }}
          />
        )}

        {/* Privacy, Blind Curtain, Live Room, Encrypted Share & Mint Accord Bar */}
        <PrivacyBanner
          blindMode={blindMode}
          onToggleBlindMode={handleToggleBlindMode}
          sealedCount={Object.keys(sealedMap).length}
          totalParticipants={currentParticipants.length}
          allRevealed={allRevealed}
          onUnsealAll={() => setAllRevealed(true)}
          onOpenLiveRoom={() => setLiveRoomModalOpen(true)}
          hasLiveRoom={Boolean(liveRoom)}
          onOpenShare={() => setShareOpen(true)}
          onOpenAccord={handleMintAccord}
        />

        {/* Active Engine Workbench */}
        <section aria-live="polite">
          {activeEngine === "rent" && (
            <RentHarmonyView
              data={rentData}
              result={rentResult}
              onChange={setRentData}
              blindMode={blindMode}
              sealedMap={sealedMap}
              allRevealed={allRevealed}
              onSealPerson={handleSealPerson}
            />
          )}

          {activeEngine === "assets" && (
            <AdjustedWinnerView
              data={assetsData}
              result={assetsResult}
              onChange={setAssetsData}
              blindMode={blindMode}
              sealedMap={sealedMap}
              allRevealed={allRevealed}
              onSealPerson={handleSealPerson}
            />
          )}

          {activeEngine === "inheritance" && (
            <KnasterEstateView
              data={knasterData}
              result={knasterResult}
              onChange={setKnasterData}
              blindMode={blindMode}
              sealedMap={sealedMap}
              allRevealed={allRevealed}
              onSealPerson={handleSealPerson}
            />
          )}

          {activeEngine === "chores" && (
            <ChoreBalanceView
              data={choreData}
              result={choreResult}
              onChange={setChoreData}
              blindMode={blindMode}
              sealedMap={sealedMap}
              allRevealed={allRevealed}
              onSealPerson={handleSealPerson}
            />
          )}

          {activeEngine === "consensus" && (
            <QuadraticConsensusView
              data={consensusData}
              result={consensusResult}
              onChange={setConsensusData}
              blindMode={blindMode}
              sealedMap={sealedMap}
              allRevealed={allRevealed}
              onSealPerson={handleSealPerson}
            />
          )}
        </section>
      </main>

      {/* Mathematical Foundation Footer */}
      <footer
        className="border-t mt-12 no-print"
        style={{
          borderColor: "var(--border)",
          backgroundColor: "var(--surface)",
        }}
      >
        <div className="max-w-6xl mx-auto px-4 sm:px-6 py-8 grid grid-cols-1 md:grid-cols-3 gap-6 text-xs">
          <div className="space-y-2">
            <div className="flex items-center gap-2 font-display text-base font-semibold">
              <EquinoxOrrery balanced size={24} />
              EQUINOX Protocol
            </div>
            <p className="leading-relaxed" style={{ color: "var(--text-muted)" }}>
              Built as a permanent public utility for humanity. Every theorem
              computes deterministically in your browser, with optional Supabase
              Realtime rooms &amp; an append-only public Accord Registry.
            </p>
          </div>

          <div className="space-y-1.5">
            <div
              className="font-semibold uppercase tracking-wider text-[11px]"
              style={{ color: "var(--accent)" }}
            >
              Peer-Reviewed Theorems Inside
            </div>
            <ul className="space-y-1" style={{ color: "var(--text-muted)" }}>
              <li>• Gal, Mash, Procaccia &amp; Zick (JACM 2016) — Maximin Rent</li>
              <li>• Brams &amp; Taylor (1996) — Adjusted Winner Procedure</li>
              <li>• Knaster &amp; Steinhaus (1946) — Sealed-Bid Surplus</li>
              <li>• Posner &amp; Weyl (2018) — Quadratic Voice Credits</li>
            </ul>
          </div>

          <div className="space-y-1.5">
            <div
              className="font-semibold uppercase tracking-wider text-[11px]"
              style={{ color: "var(--emerald)" }}
            >
              Privacy &amp; Supabase Architecture
            </div>
            <ul className="space-y-1" style={{ color: "var(--text-muted)" }}>
              <li>• Live Sealed Rooms: Supabase Realtime + atomic RPC</li>
              <li>• Immutable Registry: append-only PostgreSQL RLS ledger</li>
              <li>• Encrypted Links: PBKDF2-SHA256 + AES-256-GCM in #hash</li>
              <li>• Accord Receipts: Canonical JSON + SHA-256 tamper proof</li>
            </ul>
          </div>
        </div>
      </footer>

      {/* Modals */}
      <LiveRoomModal
        open={liveRoomModalOpen}
        onClose={() => setLiveRoomModalOpen(false)}
        engineLabel={currentEngineLabel}
        participantNames={currentParticipants}
        onCreateRoom={handleCreateLiveRoom}
        onJoinRoom={handleJoinLiveRoom}
      />
      <ShareLinkModal
        open={shareOpen}
        onClose={() => setShareOpen(false)}
        envelope={currentEnvelope}
      />
      <AccordModal
        open={accordOpen}
        initialTab={accordInitialTab}
        initialLookupCode={accordLookupCode}
        onClose={() => setAccordOpen(false)}
        certificate={certificate}
        onPublished={refreshRegistryCount}
      />
      <DecryptHashModal
        open={decryptOpen}
        error={decryptError}
        onDecrypt={handleDecryptHash}
        onCancel={() => setDecryptOpen(false)}
      />
    </div>
  );
}

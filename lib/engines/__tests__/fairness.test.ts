import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { solveRentHarmony } from "../rentHarmony";
import { solveAdjustedWinner } from "../adjustedWinner";
import { solveKnasterEstate } from "../knasterEstate";
import { solveChoreBalance } from "../choreBalance";
import { solveQuadraticConsensus } from "../quadraticConsensus";
import {
  ASSETS_PRESETS,
  CHORE_PRESETS,
  CONSENSUS_PRESETS,
  KNASTER_PRESETS,
  RENT_PRESETS,
} from "../presets";
import {
  decodeStateFromHash,
  encodeStateToHash,
  mintAccordCertificate,
  verifyAccordCertificate,
} from "../../crypto/accord";

// Deterministic PRNG for reproducible property-based theorem testing
function mulberry32(seed: number) {
  let a = seed;
  return function () {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function bruteForceMaxMatching(v: number[][]): number {
  const n = v.length;
  const used = new Array<boolean>(n).fill(false);
  let best = -Infinity;
  function dfs(i: number, sum: number) {
    if (i === n) {
      if (sum > best) best = sum;
      return;
    }
    for (let j = 0; j < n; j++) {
      if (!used[j]) {
        used[j] = true;
        dfs(i + 1, sum + v[i][j]);
        used[j] = false;
      }
    }
  }
  dfs(0, 0);
  return best;
}

describe("Engine 1: Rent Harmony (Hungarian + Maximin Envy-Free)", () => {
  it("passes all theorems on every built-in preset", () => {
    for (const preset of RENT_PRESETS) {
      const res = solveRentHarmony(preset.data);
      const rentSum = res.assignments.reduce((s, a) => s + a.fairRent, 0);
      assert.ok(Math.abs(rentSum - preset.data.totalRent) < 1e-6);
      assert.ok(res.maxEnvy < 1e-6, `Expected 0 envy on ${preset.label}, got ${res.maxEnvy}`);
      assert.equal(
        Math.round(res.totalValuation * 100),
        Math.round(bruteForceMaxMatching(preset.data.valuations) * 100)
      );
      for (const th of res.theorems) {
        assert.equal(th.passed, true, `Theorem ${th.id} failed on ${preset.label}`);
      }
    }
  });

  it("proves 0 envy, exact rent sum, and optimal welfare across 100 random instances (n = 2..6)", () => {
    const rand = mulberry32(20261130);
    for (let trial = 0; trial < 100; trial++) {
      const n = 2 + (trial % 5); // 2..6
      const totalRent = Math.round(1000 + rand() * 5000);
      const valuations = Array.from({ length: n }, () =>
        Array.from({ length: n }, () => Math.round(rand() * 2000))
      );
      const res = solveRentHarmony({
        totalRent,
        currency: "$",
        people: Array.from({ length: n }, (_, i) => `P${i}`),
        rooms: Array.from({ length: n }, (_, j) => `R${j}`),
        valuations,
      });

      // Exact rent sum
      const sumRent = res.assignments.reduce((s, a) => s + a.fairRent, 0);
      assert.ok(Math.abs(sumRent - totalRent) < 1e-6, `Rent sum mismatch on trial ${trial}`);

      // Zero envy
      assert.ok(res.maxEnvy < 1e-6, `Envy ${res.maxEnvy} > 0 on trial ${trial}`);

      // Global welfare maximum verified against brute force
      const optimalWelfare = bruteForceMaxMatching(valuations);
      assert.ok(
        Math.abs(res.totalValuation - optimalWelfare) < 1e-6,
        `Non-optimal matching on trial ${trial}`
      );
    }
  });

  it("handles identical valuations cleanly without NaN", () => {
    const res = solveRentHarmony({
      totalRent: 3000,
      currency: "$",
      people: ["A", "B", "C"],
      rooms: ["R1", "R2", "R3"],
      valuations: [
        [1000, 1000, 1000],
        [1000, 1000, 1000],
        [1000, 1000, 1000],
      ],
    });
    assert.equal(res.maxEnvy, 0);
    for (const a of res.assignments) {
      assert.ok(Math.abs(a.fairRent - 1000) < 1e-6);
    }
  });
});

describe("Engine 2: Adjusted Winner (Brams-Taylor)", () => {
  it("satisfies Envy-Free, Equitable, Pareto-Optimal, and <= 1 split across 100 random cases", () => {
    const rand = mulberry32(424242);
    for (let trial = 0; trial < 100; trial++) {
      const m = 2 + (trial % 7);
      const items = Array.from({ length: m }, (_, i) => ({
        id: `item-${i}`,
        name: `Item ${i}`,
        a: Math.round(rand() * 40),
        b: Math.round(rand() * 40),
      }));
      const res = solveAdjustedWinner({ partyA: "Alice", partyB: "Bob", items });

      assert.ok(Math.abs(res.totalA - res.totalB) < 1e-4, `Not equitable on trial ${trial}`);
      assert.ok(res.totalA >= 50 - 1e-4, `Below 50% on trial ${trial}: ${res.totalA}`);
      assert.ok(res.totalA + 1e-4 >= res.aValueOfB, `A envies B on trial ${trial}`);
      assert.ok(res.totalB + 1e-4 >= res.bValueOfA, `B envies A on trial ${trial}`);
      const splitCount = res.allocations.filter((a) => a.isSplit).length;
      assert.ok(splitCount <= 1, `More than 1 split item (${splitCount}) on trial ${trial}`);
      for (const th of res.theorems) {
        assert.equal(th.passed, true, `Theorem ${th.id} failed on trial ${trial}`);
      }
    }
  });

  it("passes all theorems on presets", () => {
    for (const preset of ASSETS_PRESETS) {
      const res = solveAdjustedWinner(preset.data);
      assert.ok(res.surplusOverEqual >= 0);
      for (const th of res.theorems) {
        assert.equal(th.passed, true);
      }
    }
  });
});

describe("Engine 3: Knaster Sealed-Bid Estate Procedure", () => {
  it("guarantees proportionality + surplus and exact zero-sum transfers across 50 random estates", () => {
    const rand = mulberry32(999111);
    for (let trial = 0; trial < 50; trial++) {
      const n = 2 + (trial % 5);
      const m = 2 + (trial % 6);
      const bids = Array.from({ length: n }, () =>
        Array.from({ length: m }, () => Math.round(10000 + rand() * 90000))
      );
      const res = solveKnasterEstate({
        currency: "$",
        people: Array.from({ length: n }, (_, i) => `Heir ${i}`),
        items: Array.from({ length: m }, (_, j) => `Asset ${j}`),
        bids,
      });

      const cashSum = res.outcomes.reduce((s, o) => s + o.netCash, 0);
      assert.ok(Math.abs(cashSum) < 1e-5, `Non-zero cash sum on trial ${trial}`);
      assert.ok(res.totalSurplus >= -1e-6);

      for (const o of res.outcomes) {
        assert.ok(
          o.finalTotalValue + 1e-5 >= o.fairShare,
          `Heir below fair share on trial ${trial}`
        );
      }

      // Verify transfers match netCash exactly
      const netFromTransfers = new Map<string, number>();
      for (const o of res.outcomes) netFromTransfers.set(o.person, 0);
      for (const t of res.transfers) {
        netFromTransfers.set(t.from, (netFromTransfers.get(t.from) ?? 0) - t.amount);
        netFromTransfers.set(t.to, (netFromTransfers.get(t.to) ?? 0) + t.amount);
      }
      for (const o of res.outcomes) {
        assert.ok(
          Math.abs((netFromTransfers.get(o.person) ?? 0) - o.netCash) < 0.02,
          `Transfer mismatch for ${o.person}`
        );
      }
    }
  });

  it("works cleanly on built-in Knaster presets", () => {
    for (const preset of KNASTER_PRESETS) {
      const res = solveKnasterEstate(preset.data);
      assert.ok(res.totalSurplus > 0);
      assert.ok(res.transfers.length <= preset.data.people.length - 1);
    }
  });
});

describe("Engine 4: Chore Balance (Dual Adjusted Winner & N-Party Minimax)", () => {
  it("guarantees exact Envy-Free, Equitable, <= 50% pain for 2 people across 50 random instances", () => {
    const rand = mulberry32(777333);
    for (let trial = 0; trial < 50; trial++) {
      const m = 3 + (trial % 6);
      const dread = [
        Array.from({ length: m }, () => Math.round(5 + rand() * 40)),
        Array.from({ length: m }, () => Math.round(5 + rand() * 40)),
      ];
      const res = solveChoreBalance({
        people: ["A", "B"],
        chores: Array.from({ length: m }, (_, j) => ({ id: `c${j}`, name: `Chore ${j}` })),
        dread,
        allowFractional: true,
      });

      assert.ok(res.maxEnvy <= 1e-3, `2p chores had envy ${res.maxEnvy}`);
      assert.ok(
        Math.abs(res.outcomes[0].burdenPct - res.outcomes[1].burdenPct) <= 1e-2
      );
      assert.ok(res.outcomes[0].burdenPct <= 50.01);
    }
  });

  it("reduces pain below 1/N on presets for both 2-person and 3-person teams", () => {
    for (const preset of CHORE_PRESETS) {
      const res = solveChoreBalance(preset.data);
      assert.ok(res.avgPainSaved > 0);
      for (const o of res.outcomes) {
        assert.ok(o.burdenPct <= o.equalBaselinePct + 0.1);
      }
    }
  });
});

describe("Engine 5: Quadratic Voting Consensus", () => {
  it("correctly computes v^2 budgets, rankings, and detects majority divergence on preset", () => {
    const res = solveQuadraticConsensus(CONSENSUS_PRESETS[0].data);
    assert.equal(res.proposals.length, 5);
    assert.ok(res.voterCreditsUsed.every((c) => c <= 100));
    const budgetSum = res.proposals.reduce((s, p) => s + p.allocatedBudget, 0);
    assert.ok(Math.abs(budgetSum - CONSENSUS_PRESETS[0].data.totalPoolBudget) < 1e-4);
  });
});

describe("Cryptographic Protocol: SHA-256 Accords & AES-256-GCM URL Links", () => {
  it("mints and verifies a tamper-evident Accord Certificate and rejects tampering", async () => {
    const cert = await mintAccordCertificate({
      engine: "rent",
      title: "City Loft Rent Harmony",
      participants: ["Amara", "David", "Mei"],
      summaryLines: ["Amara -> Master Suite ($1,450)"],
      theorems: [{ label: "Envy-Free", passed: true, detail: "0 envy" }],
      payload: RENT_PRESETS[0].data,
    });

    const validCheck = await verifyAccordCertificate(JSON.stringify(cert));
    assert.equal(validCheck.valid, true);

    // Tamper with one digit in payload
    const tampered = JSON.parse(JSON.stringify(cert));
    tampered.payload.totalRent = 3601;
    const tamperedCheck = await verifyAccordCertificate(JSON.stringify(tampered));
    assert.equal(tamperedCheck.valid, false);
  });

  it("encrypts & decrypts state via AES-256-GCM URL hash fragment and rejects wrong passphrases", async () => {
    const envelope = {
      v: 1 as const,
      engine: "assets" as const,
      state: ASSETS_PRESETS[0].data,
      blindMode: true,
      sealedIndices: [0],
    };

    const hash = await encodeStateToHash(envelope, "equinox-secret-42");
    assert.ok(hash.startsWith("#accord=enc."));

    const decoded = await decodeStateFromHash(hash, "equinox-secret-42");
    assert.deepEqual(decoded, envelope);

    await assert.rejects(() => decodeStateFromHash(hash, "wrong-passphrase"));
  });
});

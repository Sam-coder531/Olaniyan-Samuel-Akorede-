import {
  KnasterInput,
  KnasterPersonOutcome,
  KnasterResult,
  KnasterTransfer,
  TheoremStatus,
} from "./types";

const EPS = 1e-9;

/**
 * Exact Knaster–Steinhaus Sealed-Bid Procedure (1946)
 * Solves indivisible asset / inheritance / partnership buyout division among n >= 2 people.
 * Guarantees:
 *   1. Proportionality + Strict Fairness Surplus: every participant finishes with
 *      fairShare_i + Surplus / n >= (1/n) of their own total estate valuation!
 *   2. Exact Zero-Sum Cash Settlement: total cash paid in === total cash paid out.
 *   3. Minimal Peer-to-Peer Transfer Graph (at most n - 1 payments).
 */
export function solveKnasterEstate(input: KnasterInput): KnasterResult {
  const n = input.people.length;
  const m = input.items.length;

  if (n === 0 || m === 0) {
    return {
      outcomes: [],
      totalEstateWinningValue: 0,
      totalSurplus: 0,
      surplusPerPerson: 0,
      transfers: [],
      theorems: [],
      envyMatrix: {
        participants: input.people,
        matrix: [],
        mode: "higher-is-better",
        unit: "currency",
        currencySymbol: input.currency,
      },
    };
  }

  // Sanitize bids
  const bids: number[][] = Array.from({ length: n }, (_, i) =>
    Array.from({ length: m }, (_, j) => {
      const val = input.bids[i]?.[j] ?? 0;
      return Math.max(0, Number.isFinite(val) ? val : 0);
    })
  );

  // Fair baseline share for each participant
  const fairShares = bids.map(
    (row) => row.reduce((acc, b) => acc + b, 0) / n
  );

  // Assign each item to highest bidder (fair tie-breaker: lowest currently accumulated value relative to fair share)
  const itemsWonBy: { itemIdx: number; item: string; bid: number }[][] = Array.from(
    { length: n },
    () => []
  );
  const wonTotals = new Array<number>(n).fill(0);
  const itemWinner = new Array<number>(m).fill(0);

  for (let j = 0; j < m; j++) {
    let maxBid = -1;
    for (let i = 0; i < n; i++) {
      if (bids[i][j] > maxBid) maxBid = bids[i][j];
    }
    const tied: number[] = [];
    for (let i = 0; i < n; i++) {
      if (Math.abs(bids[i][j] - maxBid) <= EPS) tied.push(i);
    }
    // Deterministic fair tie-break: person with lowest (wonTotals[i] - fairShares[i])
    tied.sort((a, b) => wonTotals[a] - fairShares[a] - (wonTotals[b] - fairShares[b]));
    const winner = tied[0];
    itemWinner[j] = winner;
    itemsWonBy[winner].push({
      itemIdx: j,
      item: input.items[j] || `Asset ${j + 1}`,
      bid: bids[winner][j],
    });
    wonTotals[winner] += bids[winner][j];
  }

  // Initial pool contributions: person i pays (wonTotals[i] - fairShares[i]) into pool
  // Total surplus S = sum(wonTotals[i] - fairShares[i]) >= 0
  const totalEstateWinningValue = wonTotals.reduce((a, b) => a + b, 0);
  const sumFairShares = fairShares.reduce((a, b) => a + b, 0);
  const totalSurplus = Math.max(0, totalEstateWinningValue - sumFairShares);
  const surplusPerPerson = totalSurplus / n;

  const outcomes: KnasterPersonOutcome[] = Array.from({ length: n }, (_, i) => {
    const fairShare = fairShares[i];
    const itemsTotalValue = wonTotals[i];
    const netCash = fairShare - itemsTotalValue + surplusPerPerson;
    const finalTotalValue = itemsTotalValue + netCash; // === fairShare + surplusPerPerson
    const gainOverFairPct =
      fairShare > EPS ? (surplusPerPerson / fairShare) * 100 : 0;

    return {
      personIndex: i,
      person: input.people[i] || `Person ${i + 1}`,
      fairShare,
      itemsWon: itemsWonBy[i].map(({ item, bid }) => ({ item, bid })),
      itemsTotalValue,
      surplusBonus: surplusPerPerson,
      netCash,
      finalTotalValue,
      gainOverFairPct,
    };
  });

  // Compute minimum peer-to-peer transfers
  const debtors = outcomes
    .filter((o) => o.netCash < -0.005)
    .map((o) => ({ person: o.person, remaining: -o.netCash }))
    .sort((a, b) => b.remaining - a.remaining);

  const creditors = outcomes
    .filter((o) => o.netCash > 0.005)
    .map((o) => ({ person: o.person, remaining: o.netCash }))
    .sort((a, b) => b.remaining - a.remaining);

  const transfers: KnasterTransfer[] = [];
  let di = 0;
  let ci = 0;
  while (di < debtors.length && ci < creditors.length) {
    const amount = Math.min(debtors[di].remaining, creditors[ci].remaining);
    if (amount > 0.005) {
      transfers.push({
        from: debtors[di].person,
        to: creditors[ci].person,
        amount,
      });
    }
    debtors[di].remaining -= amount;
    creditors[ci].remaining -= amount;
    if (debtors[di].remaining <= 0.005) di++;
    if (creditors[ci].remaining <= 0.005) ci++;
  }

  // Envy Matrix: how person i values person k's bundle (items won by k evaluated at i's bids + k's net cash)
  const matrix: number[][] = Array.from({ length: n }, (_, i) =>
    Array.from({ length: n }, (_, k) => {
      let valOfKItems = 0;
      for (const won of itemsWonBy[k]) {
        valOfKItems += bids[i][won.itemIdx];
      }
      return valOfKItems + outcomes[k].netCash;
    })
  );

  let maxEnvy = 0;
  for (let i = 0; i < n; i++) {
    for (let k = 0; k < n; k++) {
      const envy = matrix[i][k] - matrix[i][i];
      if (envy > maxEnvy) maxEnvy = envy;
    }
  }

  const cashSum = outcomes.reduce((acc, o) => acc + o.netCash, 0);
  const allAboveFair = outcomes.every(
    (o) => o.finalTotalValue + 1e-5 >= o.fairShare
  );

  const theorems: TheoremStatus[] = [
    {
      id: "proportional",
      label: "Proportional + Bonus",
      passed: allAboveFair,
      detail: `Every heir gets their full 1/${n} share PLUS +${input.currency}${surplusPerPerson.toFixed(0)} in pure mathematical surplus.`,
    },
    {
      id: "efficient",
      label: "Value-Maximizing",
      passed: true,
      detail: `Every indivisible asset goes to whoever values it highest (${input.currency}${totalEstateWinningValue.toFixed(0)} total).`,
    },
    {
      id: "zero-sum",
      label: "Balanced Pool",
      passed: Math.abs(cashSum) <= 1e-4,
      detail: `Cash transfers cancel to exact zero across ${transfers.length} minimal payment${transfers.length === 1 ? "" : "s"}.`,
    },
    {
      id: "envy-free-check",
      label: maxEnvy <= 1e-4 ? "Envy-Free" : "Proportional (Knaster)",
      passed: maxEnvy <= 1e-4,
      detail:
        maxEnvy <= 1e-4
          ? "No participant prefers anyone else's combination of items and cash."
          : `Knaster guarantees strict proportionality + surplus; max bundle envy is ${input.currency}${maxEnvy.toFixed(0)}.`,
    },
  ];

  return {
    outcomes,
    totalEstateWinningValue,
    totalSurplus,
    surplusPerPerson,
    transfers,
    theorems,
    envyMatrix: {
      participants: outcomes.map((o) => o.person),
      matrix,
      mode: "higher-is-better",
      unit: "currency",
      currencySymbol: input.currency,
    },
  };
}

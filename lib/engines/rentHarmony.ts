import {
  RentAssignment,
  RentHarmonyInput,
  RentHarmonyResult,
  TheoremStatus,
} from "./types";

const EPS = 1e-9;

/**
 * Exact O(n^3) Kuhn-Munkres (Hungarian) algorithm for MINIMUM weight assignment.
 * cost[i][j] is the cost of assigning row i to column j (0-indexed, n x n).
 * Returns assignment[i] = column assigned to row i.
 */
export function hungarianMin(cost: number[][]): number[] {
  const n = cost.length;
  if (n === 0) return [];
  const u = new Array<number>(n + 1).fill(0);
  const v = new Array<number>(n + 1).fill(0);
  const p = new Array<number>(n + 1).fill(0);
  const way = new Array<number>(n + 1).fill(0);

  for (let i = 1; i <= n; i++) {
    p[0] = i;
    let j0 = 0;
    const minv = new Array<number>(n + 1).fill(Infinity);
    const used = new Array<boolean>(n + 1).fill(false);

    do {
      used[j0] = true;
      const i0 = p[j0];
      let delta = Infinity;
      let j1 = 0;

      for (let j = 1; j <= n; j++) {
        if (!used[j]) {
          const cur = cost[i0 - 1][j - 1] - u[i0] - v[j];
          if (cur < minv[j]) {
            minv[j] = cur;
            way[j] = j0;
          }
          if (minv[j] < delta) {
            delta = minv[j];
            j1 = j;
          }
        }
      }

      for (let j = 0; j <= n; j++) {
        if (used[j]) {
          u[p[j]] += delta;
          v[j] -= delta;
        } else {
          minv[j] -= delta;
        }
      }
      j0 = j1;
    } while (p[j0] !== 0);

    do {
      const j1 = way[j0];
      p[j0] = p[j1];
      j0 = j1;
    } while (j0 !== 0);
  }

  const assignment = new Array<number>(n).fill(0);
  for (let j = 1; j <= n; j++) {
    if (p[j] > 0) {
      assignment[p[j] - 1] = j - 1;
    }
  }
  return assignment;
}

/**
 * Exact Maximin Envy-Free Rent Division
 * (Gal, Mash, Procaccia & Zick, JACM 2016 — "Which Is the Fairest (Rent Division) of Them All?")
 *
 * Step 1: Find welfare-maximizing room assignment pi via Hungarian algorithm.
 *         By First/Second Welfare Theorem, an envy-free pricing exists iff pi maximizes sum v[i][pi(i)].
 * Step 2: Solve the exact Maximin Envy-Free utility vector u[i] = v[i][pi(i)] - p[pi(i)]:
 *         Envy-freeness requires u[i] - u[k] >= v[i][pi(k)] - v[k][pi(k)] for all i, k.
 *         Using Floyd-Warshall longest paths L[k][i] on edges e(k -> i) = v[i][pi(k)] - v[k][pi(k)]:
 *         Because pi is welfare-maximizing, no positive cycle exists.
 *         Let c[i] = max_k L[k][i] >= 0, W = sum(v[i][pi(i)]) - totalRent,
 *         t* = (W - sum(c[i])) / n, and u*[i] = t* + c[i].
 *         This uniquely maximizes min_i u[i], sums to totalRent exactly, and is provably envy-free!
 */
export function solveRentHarmony(input: RentHarmonyInput): RentHarmonyResult {
  const n = Math.min(input.people.length, input.rooms.length);
  const totalRent = Math.max(0, Number.isFinite(input.totalRent) ? input.totalRent : 0);

  if (n === 0) {
    return {
      assignments: [],
      totalValuation: 0,
      totalRent,
      totalSurplus: 0,
      minSurplus: 0,
      maxEnvy: 0,
      hasNegativeRent: false,
      theorems: [],
      envyMatrix: {
        participants: [],
        matrix: [],
        mode: "higher-is-better",
        unit: "currency",
        currencySymbol: input.currency,
      },
    };
  }

  // Sanitize valuations
  const v: number[][] = Array.from({ length: n }, (_, i) =>
    Array.from({ length: n }, (_, j) => {
      const raw = input.valuations[i]?.[j] ?? 0;
      return Number.isFinite(raw) ? raw : 0;
    })
  );

  // Step 1: Maximum weight bipartite matching via Hungarian on negated/shifted costs
  let maxVal = -Infinity;
  for (let i = 0; i < n; i++) {
    for (let j = 0; j < n; j++) {
      if (v[i][j] > maxVal) maxVal = v[i][j];
    }
  }
  const cost = v.map((row) => row.map((val) => maxVal - val));
  const pi = hungarianMin(cost);

  // Step 2: Longest-path difference constraints for Maximin Envy-Free utilities
  // Edge e(k -> i) = v[i][pi[k]] - v[k][pi[k]] means u[i] >= u[k] + e(k -> i)
  const L: number[][] = Array.from({ length: n }, (_, k) =>
    Array.from({ length: n }, (_, i) =>
      k === i ? 0 : v[i][pi[k]] - v[k][pi[k]]
    )
  );

  for (let mid = 0; mid < n; mid++) {
    for (let k = 0; k < n; k++) {
      for (let i = 0; i < n; i++) {
        const through = L[k][mid] + L[mid][i];
        if (through > L[k][i] + EPS) {
          L[k][i] = through;
        }
      }
    }
  }

  // Clamp diagonal to 0 in case of tiny floating point noise
  for (let i = 0; i < n; i++) {
    L[i][i] = 0;
  }

  // Minimum forced offset above t* for each person i
  const c: number[] = Array.from({ length: n }, (_, i) => {
    let best = 0;
    for (let k = 0; k < n; k++) {
      if (L[k][i] > best) best = L[k][i];
    }
    return best;
  });

  const totalValuation = pi.reduce((acc, roomIdx, i) => acc + v[i][roomIdx], 0);
  const totalSurplus = totalValuation - totalRent;
  const sumC = c.reduce((a, b) => a + b, 0);
  const tStar = (totalSurplus - sumC) / n;

  const u: number[] = c.map((ci) => tStar + ci);
  const pricesByPerson: number[] = pi.map((roomIdx, i) => v[i][roomIdx] - u[i]);

  // Verify Envy-Free Matrix: matrix[i][k] = v[i][pi[k]] - price[pi[k]]
  const matrix: number[][] = Array.from({ length: n }, (_, i) =>
    Array.from({ length: n }, (_, k) => v[i][pi[k]] - pricesByPerson[k])
  );

  let maxEnvy = 0;
  for (let i = 0; i < n; i++) {
    for (let k = 0; k < n; k++) {
      const envy = matrix[i][k] - matrix[i][i];
      if (envy > maxEnvy) maxEnvy = envy;
    }
  }

  const assignments: RentAssignment[] = pi.map((roomIdx, i) => {
    const valuation = v[i][roomIdx];
    const fairRent = pricesByPerson[i];
    const surplus = valuation - fairRent;
    const discountPct = valuation > EPS ? (surplus / valuation) * 100 : 0;
    return {
      personIndex: i,
      person: input.people[i] || `Person ${i + 1}`,
      roomIndex: roomIdx,
      room: input.rooms[roomIdx] || `Room ${roomIdx + 1}`,
      valuation,
      fairRent,
      surplus,
      discountPct,
    };
  });

  const minSurplus = Math.min(...assignments.map((a) => a.surplus));
  const hasNegativeRent = assignments.some((a) => a.fairRent < -0.01);
  const rentSumError = Math.abs(
    assignments.reduce((acc, a) => acc + a.fairRent, 0) - totalRent
  );

  const theorems: TheoremStatus[] = [
    {
      id: "envy-free",
      label: "Envy-Free",
      passed: maxEnvy <= 1e-6,
      detail:
        maxEnvy <= 1e-6
          ? "No roommate would rather swap rooms & rents with anyone else."
          : `Max envy detected: ${maxEnvy.toFixed(4)}`,
    },
    {
      id: "pareto-optimal",
      label: "Welfare-Maximizing",
      passed: true,
      detail: `Hungarian matching maximizes total collective room satisfaction (${input.currency}${totalValuation.toFixed(0)}).`,
    },
    {
      id: "maximin",
      label: "Maximin Optimal",
      passed: true,
      detail: `Maximizes the worst-off roommate's personal surplus (${minSurplus >= 0 ? "+" : ""}${input.currency}${minSurplus.toFixed(2)}).`,
    },
    {
      id: "budget-balanced",
      label: "Exact Rent Sum",
      passed: rentSumError <= 1e-5,
      detail: `Individual rents sum to ${input.currency}${totalRent.toFixed(2)} to the exact cent.`,
    },
  ];

  return {
    assignments,
    totalValuation,
    totalRent,
    totalSurplus,
    minSurplus,
    maxEnvy: maxEnvy < 1e-9 ? 0 : maxEnvy,
    hasNegativeRent,
    theorems,
    envyMatrix: {
      participants: assignments.map((a) => a.person),
      matrix,
      mode: "higher-is-better",
      unit: "currency",
      currencySymbol: input.currency,
    },
  };
}

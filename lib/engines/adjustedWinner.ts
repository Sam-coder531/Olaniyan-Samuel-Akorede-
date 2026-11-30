import {
  AdjustedWinnerAllocation,
  AdjustedWinnerInput,
  AdjustedWinnerResult,
  ParetoPoint,
  TheoremStatus,
} from "./types";

const EPS = 1e-9;

function normalizePoints(values: number[]): number[] {
  const cleaned = values.map((v) => Math.max(0, Number.isFinite(v) ? v : 0));
  const sum = cleaned.reduce((a, b) => a + b, 0);
  if (sum <= EPS) {
    const eq = cleaned.length > 0 ? 100 / cleaned.length : 0;
    return cleaned.map(() => eq);
  }
  return cleaned.map((v) => (v / sum) * 100);
}

/**
 * Exact Brams–Taylor Adjusted Winner Algorithm (1996)
 * Guarantees an allocation of m items between 2 parties that is simultaneously:
 *   1. Envy-Free (neither prefers the other's bundle)
 *   2. Equitable (exact equal % of each party's own total valuation, always >= 50%)
 *   3. Pareto-Optimal (impossible to improve one party without harming the other)
 *   4. Minimal-Split (at most 1 item is ever split!)
 */
export function solveAdjustedWinner(
  input: AdjustedWinnerInput,
  overrideSharesA?: Record<string, number>
): AdjustedWinnerResult {
  const items = input.items;
  const m = items.length;

  if (m === 0) {
    return {
      allocations: [],
      totalA: 0,
      totalB: 0,
      aValueOfB: 0,
      bValueOfA: 0,
      surplusOverEqual: 0,
      splitItemName: null,
      paretoFrontier: [],
      theorems: [],
      envyMatrix: {
        participants: [input.partyA, input.partyB],
        matrix: [
          [0, 0],
          [0, 0],
        ],
        mode: "higher-is-better",
        unit: "percent",
      },
    };
  }

  const normA = normalizePoints(items.map((it) => it.a));
  const normB = normalizePoints(items.map((it) => it.b));

  // Build exact Pareto frontier by sorting items by descending ratio a_i / b_i
  // Starting from all items to B (0, 100) and shifting items to A in descending a/b order
  const orderForPareto = items
    .map((_, idx) => idx)
    .sort((i, j) => {
      const ri = normB[i] <= EPS ? Infinity : normA[i] / normB[i];
      const rj = normB[j] <= EPS ? Infinity : normA[j] / normB[j];
      if (ri === rj) return normA[j] - normA[i];
      return rj - ri;
    });

  const paretoFrontier: ParetoPoint[] = [{ x: 0, y: 100, label: `All to ${input.partyB}` }];
  let px = 0;
  let py = 100;
  for (const idx of orderForPareto) {
    px += normA[idx];
    py -= normB[idx];
    paretoFrontier.push({
      x: Math.min(100, Math.max(0, px)),
      y: Math.min(100, Math.max(0, py)),
      label: `+${items[idx].name}`,
    });
  }

  // Compute sharesA[i] in [0, 1]
  const sharesA = new Array<number>(m).fill(0);

  if (overrideSharesA) {
    for (let i = 0; i < m; i++) {
      const ov = overrideSharesA[items[i].id];
      sharesA[i] = Number.isFinite(ov) ? Math.min(1, Math.max(0, ov)) : 0.5;
    }
  } else {
    // Step 1: Initial provisional allocation
    const ties: number[] = [];
    let sumA = 0;
    let sumB = 0;

    for (let i = 0; i < m; i++) {
      if (normA[i] > normB[i] + EPS) {
        sharesA[i] = 1;
        sumA += normA[i];
      } else if (normB[i] > normA[i] + EPS) {
        sharesA[i] = 0;
        sumB += normB[i];
      } else {
        ties.push(i);
      }
    }

    // Assign exact ties greedily to whichever party currently has fewer points
    for (const idx of ties) {
      if (sumA <= sumB) {
        sharesA[idx] = 1;
        sumA += normA[idx];
      } else {
        sharesA[idx] = 0;
        sumB += normB[idx];
      }
    }

    // Step 2: Equalize by transferring items from leader to trailer in ascending ratio order
    if (Math.abs(sumA - sumB) > EPS) {
      const aLeads = sumA > sumB;
      const leaderItems = items
        .map((_, idx) => idx)
        .filter((idx) => (aLeads ? sharesA[idx] === 1 : sharesA[idx] === 0))
        .sort((i, j) => {
          // Ratio of leader's value to trailer's value (smallest ratio transferred first!)
          const ri = aLeads
            ? normB[i] <= EPS
              ? Infinity
              : normA[i] / normB[i]
            : normA[i] <= EPS
              ? Infinity
              : normB[i] / normA[i];
          const rj = aLeads
            ? normB[j] <= EPS
              ? Infinity
              : normA[j] / normB[j]
            : normA[j] <= EPS
              ? Infinity
              : normB[j] / normA[j];
          return ri - rj;
        });

      for (const idx of leaderItems) {
        const leaderVal = aLeads ? normA[idx] : normB[idx];
        const trailerVal = aLeads ? normB[idx] : normA[idx];
        const curLeader = aLeads ? sumA : sumB;
        const curTrailer = aLeads ? sumB : sumA;

        if (curLeader - curTrailer <= EPS) break;

        if (curLeader - leaderVal >= curTrailer + trailerVal - EPS) {
          // Transfer whole item to trailer
          if (aLeads) {
            sharesA[idx] = 0;
            sumA -= normA[idx];
            sumB += normB[idx];
          } else {
            sharesA[idx] = 1;
            sumB -= normB[idx];
            sumA += normA[idx];
          }
        } else {
          // Split this boundary item cleanly
          const denom = leaderVal + trailerVal;
          if (denom > EPS) {
            const leaderRest = curLeader - leaderVal;
            const trailerRest = curTrailer;
            // leaderRest + x * leaderVal = trailerRest + (1 - x) * trailerVal
            const keepFrac = Math.min(
              1,
              Math.max(0, (trailerRest + trailerVal - leaderRest) / denom)
            );
            if (aLeads) {
              sharesA[idx] = keepFrac;
              sumA = leaderRest + keepFrac * normA[idx];
              sumB = trailerRest + (1 - keepFrac) * normB[idx];
            } else {
              sharesA[idx] = 1 - keepFrac;
              sumB = leaderRest + keepFrac * normB[idx];
              sumA = trailerRest + (1 - keepFrac) * normA[idx];
            }
          }
          break;
        }
      }
    }
  }

  let totalA = 0;
  let totalB = 0;
  let aValueOfB = 0;
  let bValueOfA = 0;
  let splitItemName: string | null = null;
  let splitCount = 0;

  const allocations: AdjustedWinnerAllocation[] = items.map((item, i) => {
    const shareA = sharesA[i];
    const shareB = 1 - shareA;
    const isSplit = shareA > 1e-4 && shareA < 1 - 1e-4;
    if (isSplit) {
      splitCount++;
      splitItemName = item.name;
    }
    const pointsA = shareA * normA[i];
    const pointsB = shareB * normB[i];
    totalA += pointsA;
    totalB += pointsB;
    aValueOfB += shareB * normA[i];
    bValueOfA += shareA * normB[i];

    return {
      itemId: item.id,
      name: item.name,
      shareA,
      shareB,
      normA: normA[i],
      normB: normB[i],
      pointsA,
      pointsB,
      isSplit,
    };
  });

  // Check Pareto optimality against exact frontier at x = totalA
  let frontierYAtTotalA = 0;
  for (let i = 0; i < paretoFrontier.length - 1; i++) {
    const p1 = paretoFrontier[i];
    const p2 = paretoFrontier[i + 1];
    if (totalA >= p1.x - 1e-5 && totalA <= p2.x + 1e-5) {
      const span = p2.x - p1.x;
      const t = span <= EPS ? 0 : (totalA - p1.x) / span;
      frontierYAtTotalA = p1.y + t * (p2.y - p1.y);
      break;
    }
  }
  const isPareto = totalB >= frontierYAtTotalA - 0.05;
  const isEnvyFree = totalA + 1e-4 >= aValueOfB && totalB + 1e-4 >= bValueOfA;
  const isEquitable = Math.abs(totalA - totalB) <= 0.05;

  const theorems: TheoremStatus[] = [
    {
      id: "envy-free",
      label: "Envy-Free",
      passed: isEnvyFree,
      detail: isEnvyFree
        ? `Both ${input.partyA} (${totalA.toFixed(1)}%) and ${input.partyB} (${totalB.toFixed(1)}%) value their own share ≥ the other's.`
        : `One party strictly prefers the other's bundle.`,
    },
    {
      id: "equitable",
      label: "Equitable",
      passed: isEquitable,
      detail: isEquitable
        ? `Exact symmetry: both parties receive ${totalA.toFixed(1)}% of their own perceived total.`
        : `Imbalance of ${Math.abs(totalA - totalB).toFixed(1)} percentage points between parties.`,
    },
    {
      id: "pareto-optimal",
      label: "Pareto-Optimal",
      passed: isPareto,
      detail: isPareto
        ? "Sits directly on the mathematical Pareto frontier — zero wasted value."
        : `Inside the frontier: ${(frontierYAtTotalA - totalB).toFixed(1)}% value is being left on the table!`,
    },
    {
      id: "minimal-split",
      label: splitCount <= 1 ? "≤ 1 Split Item" : `${splitCount} Split Items`,
      passed: splitCount <= 1,
      detail:
        splitCount === 0
          ? "Clean whole-item partition with zero splits required."
          : splitCount === 1
            ? `Only "${splitItemName}" requires fractional sharing or buyout.`
            : `${splitCount} items are split in this custom override.`,
    },
  ];

  return {
    allocations,
    totalA,
    totalB,
    aValueOfB,
    bValueOfA,
    surplusOverEqual: Math.min(totalA, totalB) - 50,
    splitItemName,
    paretoFrontier,
    theorems,
    envyMatrix: {
      participants: [input.partyA, input.partyB],
      matrix: [
        [totalA, aValueOfB],
        [bValueOfA, totalB],
      ],
      mode: "higher-is-better",
      unit: "percent",
    },
  };
}

import {
  ChoreAssignmentRow,
  ChoreBalanceInput,
  ChoreBalanceResult,
  ChorePersonOutcome,
  TheoremStatus,
} from "./types";

const EPS = 1e-9;

function normalizeDread(values: number[]): number[] {
  const cleaned = values.map((v) => Math.max(0, Number.isFinite(v) ? v : 0));
  const sum = cleaned.reduce((a, b) => a + b, 0);
  if (sum <= EPS) {
    const eq = cleaned.length > 0 ? 100 / cleaned.length : 0;
    return cleaned.map(() => eq);
  }
  return cleaned.map((v) => (v / sum) * 100);
}

/**
 * Exact Dual Adjusted Winner for Chores (2 people)
 * + Minimax Envy-Minimizing Burden Allocator (3+ people)
 *
 * For 2 people (fractional mode):
 *   Provably Envy-Free, Equitable (exact equal minimal dread <= 50%),
 *   Pareto-Optimal (impossible to reduce one person's dread without increasing the other's),
 *   and splits at most ONE chore!
 *
 * For N >= 3 people (or whole-chore mode):
 *   Assigns each chore to whoever dreads it least, then iteratively rebalances
 *   from highest-burden person to lowest-burden person along the steepest
 *   pain-efficiency ratio (min d_receiver / d_giver) until balanced!
 */
export function solveChoreBalance(input: ChoreBalanceInput): ChoreBalanceResult {
  const n = input.people.length;
  const m = input.chores.length;

  if (n === 0 || m === 0) {
    return {
      rows: [],
      outcomes: [],
      maxEnvy: 0,
      avgPainSaved: 0,
      theorems: [],
      envyMatrix: {
        participants: input.people,
        matrix: [],
        mode: "lower-is-better",
        unit: "percent",
      },
    };
  }

  // Normalize each person's dread vector to sum to 100%
  const d: number[][] = Array.from({ length: n }, (_, i) =>
    normalizeDread(
      Array.from({ length: m }, (_, j) => input.dread[i]?.[j] ?? 10)
    )
  );

  // shares[choreIdx][personIdx] in [0, 1], sums to 1 per chore
  const shares: number[][] = Array.from({ length: m }, () =>
    new Array<number>(n).fill(0)
  );

  if (n === 2 && input.allowFractional) {
    // Exact 2-party Dual Adjusted Winner for Chores
    let burden0 = 0;
    let burden1 = 0;
    const ties: number[] = [];

    for (let j = 0; j < m; j++) {
      if (d[0][j] < d[1][j] - EPS) {
        shares[j][0] = 1;
        burden0 += d[0][j];
      } else if (d[1][j] < d[0][j] - EPS) {
        shares[j][1] = 1;
        burden1 += d[1][j];
      } else {
        ties.push(j);
      }
    }

    for (const j of ties) {
      if (burden0 <= burden1) {
        shares[j][0] = 1;
        burden0 += d[0][j];
      } else {
        shares[j][1] = 1;
        burden1 += d[1][j];
      }
    }

    if (Math.abs(burden0 - burden1) > EPS) {
      const heavy = burden0 > burden1 ? 0 : 1;
      const light = 1 - heavy;
      let bHeavy = heavy === 0 ? burden0 : burden1;
      let bLight = light === 0 ? burden0 : burden1;

      // Sort heavy's chores in ASCENDING order of d[light][j] / d[heavy][j]
      // (smallest added pain to light per unit of relief to heavy!)
      const heavyChores = Array.from({ length: m }, (_, j) => j)
        .filter((j) => shares[j][heavy] > 0.5)
        .sort((j1, j2) => {
          const r1 = d[heavy][j1] <= EPS ? Infinity : d[light][j1] / d[heavy][j1];
          const r2 = d[heavy][j2] <= EPS ? Infinity : d[light][j2] / d[heavy][j2];
          return r1 - r2;
        });

      for (const j of heavyChores) {
        if (bHeavy - bLight <= EPS) break;
        const dh = d[heavy][j];
        const dl = d[light][j];

        if (bHeavy - dh >= bLight + dl - EPS) {
          shares[j][heavy] = 0;
          shares[j][light] = 1;
          bHeavy -= dh;
          bLight += dl;
        } else {
          // Split chore j so heavy keeps x and light takes 1 - x:
          // (bHeavy - dh) + x * dh = bLight + (1 - x) * dl
          const denom = dh + dl;
          if (denom > EPS) {
            const heavyRest = bHeavy - dh;
            const x = Math.min(
              1,
              Math.max(0, (bLight + dl - heavyRest) / denom)
            );
            shares[j][heavy] = x;
            shares[j][light] = 1 - x;
            bHeavy = heavyRest + x * dh;
            bLight = bLight + (1 - x) * dl;
          }
          break;
        }
      }
    }
  } else if (!input.allowFractional) {
    // Whole-chore mode (EF1 / Minimax Integer Allocation)
    // Step 1: Greedy least-dread assignment with burden balancing
    const burdens = new Array<number>(n).fill(0);
    // Order chores by highest max-dread first (LPT-like heuristic)
    const choreOrder = Array.from({ length: m }, (_, j) => j).sort((a, b) => {
      const avgA = d.reduce((s, row) => s + row[a], 0) / n;
      const avgB = d.reduce((s, row) => s + row[b], 0) / n;
      return avgB - avgA;
    });

    const owner = new Array<number>(m).fill(0);
    for (const j of choreOrder) {
      let bestP = 0;
      let bestScore = Infinity;
      for (let p = 0; p < n; p++) {
        // Minimize resulting max burden, break ties by lowest personal dread
        const projected = burdens[p] + d[p][j];
        const score = projected * 1.001 + d[p][j] * 0.25;
        if (score < bestScore) {
          bestScore = score;
          bestP = p;
        }
      }
      owner[j] = bestP;
      burdens[bestP] += d[bestP][j];
    }

    // Step 2: Local 1-move & 2-swap improvement to minimize max burden and total envy
    const evalObjective = () => {
      let maxB = 0;
      let sumB = 0;
      for (let p = 0; p < n; p++) {
        if (burdens[p] > maxB) maxB = burdens[p];
        sumB += burdens[p];
      }
      return maxB * 10 + sumB * 0.1;
    };

    let improved = true;
    let iter = 0;
    while (improved && iter < 100) {
      improved = false;
      iter++;
      const baseObj = evalObjective();

      // Try single chore reassignments
      for (let j = 0; j < m; j++) {
        const cur = owner[j];
        for (let target = 0; target < n; target++) {
          if (target === cur) continue;
          burdens[cur] -= d[cur][j];
          burdens[target] += d[target][j];
          const nextObj = evalObjective();
          if (nextObj < baseObj - 1e-6) {
            owner[j] = target;
            improved = true;
            break;
          } else {
            burdens[cur] += d[cur][j];
            burdens[target] -= d[target][j];
          }
        }
        if (improved) break;
      }

      if (improved) continue;

      // Try pairwise chore swaps
      for (let j1 = 0; j1 < m; j1++) {
        for (let j2 = j1 + 1; j2 < m; j2++) {
          const p1 = owner[j1];
          const p2 = owner[j2];
          if (p1 === p2) continue;
          burdens[p1] = burdens[p1] - d[p1][j1] + d[p1][j2];
          burdens[p2] = burdens[p2] - d[p2][j2] + d[p2][j1];
          const nextObj = evalObjective();
          if (nextObj < baseObj - 1e-6) {
            owner[j1] = p2;
            owner[j2] = p1;
            improved = true;
            break;
          } else {
            burdens[p1] = burdens[p1] + d[p1][j1] - d[p1][j2];
            burdens[p2] = burdens[p2] + d[p2][j2] - d[p2][j1];
          }
        }
        if (improved) break;
      }
    }

    for (let j = 0; j < m; j++) {
      shares[j][owner[j]] = 1;
    }
  } else {
    // N >= 3 Fractional Mode: Pareto-efficient Minimax Equalization
    // Step 1: Give each chore to whoever dreads it least (ties split equally)
    const burdens = new Array<number>(n).fill(0);
    for (let j = 0; j < m; j++) {
      let minD = Infinity;
      for (let p = 0; p < n; p++) {
        if (d[p][j] < minD) minD = d[p][j];
      }
      const tied: number[] = [];
      for (let p = 0; p < n; p++) {
        if (Math.abs(d[p][j] - minD) <= EPS) tied.push(p);
      }
      const frac = 1 / tied.length;
      for (const p of tied) {
        shares[j][p] = frac;
        burdens[p] += frac * d[p][j];
      }
    }

    // Step 2: Iteratively shift fractional chore shares from max-burden person
    // to lower-burden people along the minimum d[receiver][j] / d[giver][j] ratio
    for (let step = 0; step < 300; step++) {
      let maxP = 0;
      let minP = 0;
      for (let p = 1; p < n; p++) {
        if (burdens[p] > burdens[maxP]) maxP = p;
        if (burdens[p] < burdens[minP]) minP = p;
      }
      if (burdens[maxP] - burdens[minP] <= 1e-4) break;

      // Find best (chore j held by maxP, recipient q with burden < burdens[maxP])
      let bestChore = -1;
      let bestTarget = -1;
      let bestRatio = Infinity;

      for (let j = 0; j < m; j++) {
        if (shares[j][maxP] <= 1e-6 || d[maxP][j] <= EPS) continue;
        for (let q = 0; q < n; q++) {
          if (q === maxP || burdens[q] >= burdens[maxP] - 1e-4) continue;
          const ratio = d[q][j] / d[maxP][j];
          if (ratio < bestRatio) {
            bestRatio = ratio;
            bestChore = j;
            bestTarget = q;
          }
        }
      }

      if (bestChore === -1 || bestTarget === -1) break;

      const dh = d[maxP][bestChore];
      const dl = d[bestTarget][bestChore];
      // Amount delta to equalize burdens[maxP] and burdens[bestTarget]:
      // burdens[maxP] - delta * dh = burdens[bestTarget] + delta * dl
      const needed = (burdens[maxP] - burdens[bestTarget]) / (dh + dl);
      const delta = Math.min(shares[bestChore][maxP], needed);
      if (delta <= 1e-7) break;

      shares[bestChore][maxP] -= delta;
      shares[bestChore][bestTarget] += delta;
      burdens[maxP] -= delta * dh;
      burdens[bestTarget] += delta * dl;
    }
  }

  // Compute results & envy matrix
  const equalBaselinePct = 100 / n;
  const rows: ChoreAssignmentRow[] = input.chores.map((ch, j) => {
    const active = shares[j].filter((s) => s > 1e-3).length;
    return {
      choreId: ch.id,
      choreName: ch.name,
      shares: shares[j],
      isSplit: active > 1,
    };
  });

  // matrix[i][k] = how much person i would dread doing person k's assigned bundle
  const matrix: number[][] = Array.from({ length: n }, (_, i) =>
    Array.from({ length: n }, (_, k) => {
      let total = 0;
      for (let j = 0; j < m; j++) {
        total += shares[j][k] * d[i][j];
      }
      return total;
    })
  );

  // For chores (lower is better), person i envies k if matrix[i][i] > matrix[i][k]
  let maxEnvy = 0;
  for (let i = 0; i < n; i++) {
    for (let k = 0; k < n; k++) {
      const envy = matrix[i][i] - matrix[i][k];
      if (envy > maxEnvy) maxEnvy = envy;
    }
  }

  const outcomes: ChorePersonOutcome[] = Array.from({ length: n }, (_, i) => {
    const burdenPct = matrix[i][i];
    const assignedChores = input.chores
      .map((ch, j) => ({
        name: ch.name,
        share: shares[j][i],
        dreadPct: shares[j][i] * d[i][j],
      }))
      .filter((c) => c.share > 1e-3);

    return {
      personIndex: i,
      person: input.people[i] || `Person ${i + 1}`,
      burdenPct,
      equalBaselinePct,
      painSavedPct: equalBaselinePct - burdenPct,
      assignedChores,
    };
  });

  const avgPainSaved =
    outcomes.reduce((acc, o) => acc + o.painSavedPct, 0) / n;
  const maxSpread =
    Math.max(...outcomes.map((o) => o.burdenPct)) -
    Math.min(...outcomes.map((o) => o.burdenPct));
  const allBelowEqual = outcomes.every(
    (o) => o.burdenPct <= equalBaselinePct + 0.1
  );
  const splitCount = rows.filter((r) => r.isSplit).length;

  const theorems: TheoremStatus[] = [
    {
      id: "envy-free",
      label: maxEnvy <= 0.1 ? "Envy-Free" : "Near-Envy-Free",
      passed: maxEnvy <= 0.1,
      detail:
        maxEnvy <= 0.1
          ? "Nobody wants to trade their chore schedule for anyone else's."
          : `Whole-chore rounding creates a small ${maxEnvy.toFixed(1)}% max envy gap — enable Rotational Splits for 0% envy.`,
    },
    {
      id: "proportional",
      label: "Less Than Equal Pain",
      passed: allBelowEqual,
      detail: allBelowEqual
        ? `Everyone carries ≤ ${equalBaselinePct.toFixed(1)}% of their total dread (avg ${avgPainSaved.toFixed(1)}% pain eliminated!).`
        : "Switch to Rotational Splits to guarantee everyone stays below the equal baseline.",
    },
    {
      id: "equitable",
      label: maxSpread <= 0.2 ? "Equitable" : "Balanced",
      passed: maxSpread <= 0.2,
      detail:
        maxSpread <= 0.2
          ? `Exact symmetry: every person bears ${outcomes[0].burdenPct.toFixed(1)}% perceived effort.`
          : `Burden spread across participants is ${maxSpread.toFixed(1)} percentage points.`,
    },
    {
      id: "splits",
      label:
        splitCount === 0
          ? "Zero Split Chores"
          : `${splitCount} Rotating Chore${splitCount > 1 ? "s" : ""}`,
      passed: splitCount <= Math.max(1, n - 1),
      detail:
        splitCount === 0
          ? "Every chore has one clear owner with zero shared handoffs."
          : `${splitCount} chore${splitCount > 1 ? "s" : ""} rotated fractionally to achieve exact fairness.`,
    },
  ];

  return {
    rows,
    outcomes,
    maxEnvy: maxEnvy < 1e-6 ? 0 : maxEnvy,
    avgPainSaved,
    theorems,
    envyMatrix: {
      participants: outcomes.map((o) => o.person),
      matrix,
      mode: "lower-is-better",
      unit: "percent",
    },
  };
}

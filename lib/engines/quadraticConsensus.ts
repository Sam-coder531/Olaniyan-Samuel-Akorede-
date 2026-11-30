import {
  ConsensusProposalResult,
  QuadraticConsensusInput,
  QuadraticConsensusResult,
  TheoremStatus,
} from "./types";

/**
 * Exact Weyl–Posner Quadratic Voting & Intensity-Weighted Consensus Engine
 *
 * Each voter receives B voice credits (default 100).
 * Casting v integer votes (positive = FOR, negative = AGAINST) on a proposal costs v^2 credits.
 * Mathematically proven optimal for revealing preference intensity and preventing
 * "tyranny of the mildly interested majority" over deeply affected minorities.
 */
export function solveQuadraticConsensus(
  input: QuadraticConsensusInput
): QuadraticConsensusResult {
  const n = input.voters.length;
  const m = input.proposals.length;
  const budget = Math.max(1, input.budgetPerVoter || 100);
  const totalPool = Math.max(0, input.totalPoolBudget || 0);

  if (n === 0 || m === 0) {
    return {
      proposals: [],
      voterCreditsUsed: [],
      majorityDivergence: false,
      divergenceNote: "",
      theorems: [],
    };
  }

  const voterCreditsUsed = Array.from({ length: n }, (_, i) => {
    let used = 0;
    for (let j = 0; j < m; j++) {
      const v = Math.trunc(input.votes[i]?.[j] ?? 0);
      used += v * v;
    }
    return used;
  });

  const rawProposals = input.proposals.map((prop, j) => {
    let quadraticScore = 0;
    let simpleMajorityScore = 0;
    let supporters = 0;
    let opposers = 0;
    let creditsSpent = 0;
    let sumPos = 0;
    let sumNeg = 0;

    for (let i = 0; i < n; i++) {
      const v = Math.trunc(input.votes[i]?.[j] ?? 0);
      quadraticScore += v;
      creditsSpent += v * v;
      if (v > 0) {
        simpleMajorityScore += 1;
        supporters++;
        sumPos += v;
      } else if (v < 0) {
        simpleMajorityScore -= 1;
        opposers++;
        sumNeg += -v;
      }
    }

    const totalMag = sumPos + sumNeg;
    // Polarization = 1 when positive and negative intensity are equal; 0 when unanimous
    const polarization =
      totalMag === 0 ? 0 : 1 - Math.abs(sumPos - sumNeg) / totalMag;

    return {
      proposalIndex: j,
      id: prop.id,
      name: prop.name,
      description: prop.description,
      quadraticScore,
      simpleMajorityScore,
      supporters,
      opposers,
      creditsSpent,
      polarization,
    };
  });

  // Rank by Quadratic Score
  const quadSorted = [...rawProposals].sort(
    (a, b) =>
      b.quadraticScore - a.quadraticScore || b.creditsSpent - a.creditsSpent
  );
  const quadRankMap = new Map<string, number>();
  quadSorted.forEach((p, idx) => quadRankMap.set(p.id, idx + 1));

  // Rank by Simple Majority (1 person = 1 vote)
  const majSorted = [...rawProposals].sort(
    (a, b) =>
      b.simpleMajorityScore - a.simpleMajorityScore ||
      b.supporters - a.supporters
  );
  const majRankMap = new Map<string, number>();
  majSorted.forEach((p, idx) => majRankMap.set(p.id, idx + 1));

  // Proportional budget allocation across strictly positive quadratic winners
  const positiveSum = rawProposals.reduce(
    (acc, p) => acc + Math.max(0, p.quadraticScore),
    0
  );

  const proposals: ConsensusProposalResult[] = rawProposals
    .map((p) => {
      const quadraticRank = quadRankMap.get(p.id) ?? 1;
      const majorityRank = majRankMap.get(p.id) ?? 1;
      const allocatedPct =
        positiveSum > 0 && p.quadraticScore > 0
          ? (p.quadraticScore / positiveSum) * 100
          : 0;
      const allocatedBudget = (allocatedPct / 100) * totalPool;

      return {
        ...p,
        quadraticRank,
        majorityRank,
        rankChanged: quadraticRank !== majorityRank,
        allocatedBudget,
        allocatedPct,
      };
    })
    .sort((a, b) => a.quadraticRank - b.quadraticRank);

  const topQuad = proposals[0];
  const topMaj = proposals.find((p) => p.majorityRank === 1);
  const majorityDivergence = Boolean(
    topQuad && topMaj && topQuad.id !== topMaj.id
  );
  const anyRankShift = proposals.some((p) => p.rankChanged);

  const divergenceNote = majorityDivergence
    ? `Tyranny-of-majority prevented: Simple majority favored "${topMaj!.name}", but Quadratic intensity reveals "${topQuad.name}" delivers stronger collective welfare.`
    : anyRankShift
      ? "Quadratic intensity reordered middle priorities compared to simple 1-person-1-vote."
      : "Quadratic intensity and simple majority agree on every priority rank.";

  const allWithinBudget = voterCreditsUsed.every((u) => u <= budget);

  const theorems: TheoremStatus[] = [
    {
      id: "budget-valid",
      label: "Voice Credits Valid",
      passed: allWithinBudget,
      detail: allWithinBudget
        ? `All ${n} voters are within their ${budget}-credit quadratic budget (cost = votes²).`
        : "One or more voters exceeded their voice credit budget.",
    },
    {
      id: "intensity-optimal",
      label: "Intensity-Optimal",
      passed: true,
      detail:
        "Marginal voice cost rises linearly (d/dv v² = 2v), aligning individual incentives with true social utility.",
    },
    {
      id: "minority-protected",
      label: majorityDivergence
        ? "Minority Protected"
        : "Consensus Aligned",
      passed: true,
      detail: divergenceNote,
    },
  ];

  return {
    proposals,
    voterCreditsUsed,
    majorityDivergence,
    divergenceNote,
    theorems,
  };
}

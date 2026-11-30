export type EngineId =
  | "rent"
  | "assets"
  | "inheritance"
  | "chores"
  | "consensus";

export interface TheoremStatus {
  id: string;
  label: string;
  passed: boolean;
  detail: string;
}

export interface EnvyMatrixData {
  participants: string[];
  /**
   * matrix[i][k] = how participant i evaluates participant k's outcome.
   * For goods/rent/inheritance: higher is better (envy-free when matrix[i][i] >= matrix[i][k]).
   * For chores: lower is better (envy-free when matrix[i][i] <= matrix[i][k]).
   */
  matrix: number[][];
  mode: "higher-is-better" | "lower-is-better";
  unit: "currency" | "percent" | "points";
  currencySymbol?: string;
}

export interface RentHarmonyInput {
  totalRent: number;
  currency: string;
  people: string[];
  rooms: string[];
  /** valuations[personIdx][roomIdx] in currency units */
  valuations: number[][];
}

export interface RentAssignment {
  personIndex: number;
  person: string;
  roomIndex: number;
  room: string;
  valuation: number;
  fairRent: number;
  surplus: number; // valuation - fairRent
  discountPct: number; // relative to valuation if valuation > 0
}

export interface RentHarmonyResult {
  assignments: RentAssignment[];
  totalValuation: number;
  totalRent: number;
  totalSurplus: number;
  minSurplus: number;
  maxEnvy: number;
  hasNegativeRent: boolean;
  theorems: TheoremStatus[];
  envyMatrix: EnvyMatrixData;
}

export interface AssetItem {
  id: string;
  name: string;
  a: number;
  b: number;
}

export interface AdjustedWinnerInput {
  partyA: string;
  partyB: string;
  items: AssetItem[];
}

export interface AdjustedWinnerAllocation {
  itemId: string;
  name: string;
  /** Fraction [0, 1] assigned to Party A; Party B gets 1 - shareA */
  shareA: number;
  shareB: number;
  normA: number;
  normB: number;
  pointsA: number;
  pointsB: number;
  isSplit: boolean;
}

export interface ParetoPoint {
  x: number; // Party A %
  y: number; // Party B %
  label: string;
}

export interface AdjustedWinnerResult {
  allocations: AdjustedWinnerAllocation[];
  totalA: number; // Party A's % of their own valuation
  totalB: number; // Party B's % of their own valuation
  aValueOfB: number; // Party A's % valuation of B's bundle
  bValueOfA: number; // Party B's % valuation of A's bundle
  surplusOverEqual: number; // totalA - 50
  splitItemName: string | null;
  paretoFrontier: ParetoPoint[];
  theorems: TheoremStatus[];
  envyMatrix: EnvyMatrixData;
}

export interface KnasterInput {
  currency: string;
  people: string[];
  items: string[];
  /** bids[personIdx][itemIdx] in currency */
  bids: number[][];
}

export interface KnasterTransfer {
  from: string;
  to: string;
  amount: number;
}

export interface KnasterPersonOutcome {
  personIndex: number;
  person: string;
  fairShare: number;
  itemsWon: { item: string; bid: number }[];
  itemsTotalValue: number;
  surplusBonus: number;
  netCash: number; // positive = receives cash, negative = pays into estate
  finalTotalValue: number; // itemsTotalValue + netCash === fairShare + surplusBonus
  gainOverFairPct: number;
}

export interface KnasterResult {
  outcomes: KnasterPersonOutcome[];
  totalEstateWinningValue: number;
  totalSurplus: number;
  surplusPerPerson: number;
  transfers: KnasterTransfer[];
  theorems: TheoremStatus[];
  envyMatrix: EnvyMatrixData;
}

export interface ChoreItem {
  id: string;
  name: string;
}

export interface ChoreBalanceInput {
  people: string[];
  chores: ChoreItem[];
  /** dread[personIdx][choreIdx]: higher = dislikes more */
  dread: number[][];
  allowFractional: boolean;
}

export interface ChoreAssignmentRow {
  choreId: string;
  choreName: string;
  /** shares[personIdx] in [0, 1], sums to 1 */
  shares: number[];
  isSplit: boolean;
}

export interface ChorePersonOutcome {
  personIndex: number;
  person: string;
  burdenPct: number; // % of their own total dread
  equalBaselinePct: number; // 100 / n
  painSavedPct: number; // equalBaselinePct - burdenPct
  assignedChores: { name: string; share: number; dreadPct: number }[];
}

export interface ChoreBalanceResult {
  rows: ChoreAssignmentRow[];
  outcomes: ChorePersonOutcome[];
  maxEnvy: number;
  avgPainSaved: number;
  theorems: TheoremStatus[];
  envyMatrix: EnvyMatrixData;
}

export interface ConsensusProposal {
  id: string;
  name: string;
  description: string;
}

export interface QuadraticConsensusInput {
  budgetPerVoter: number; // default 100 voice credits
  totalPoolBudget: number; // optional currency pool to allocate proportionally
  currency: string;
  voters: string[];
  proposals: ConsensusProposal[];
  /** votes[voterIdx][proposalIdx]: integer votes (positive or negative), cost = v^2 */
  votes: number[][];
}

export interface ConsensusProposalResult {
  proposalIndex: number;
  id: string;
  name: string;
  description: string;
  quadraticScore: number;
  simpleMajorityScore: number;
  supporters: number;
  opposers: number;
  creditsSpent: number;
  polarization: number; // 0 (unanimous) to 1 (maximally divided)
  quadraticRank: number;
  majorityRank: number;
  rankChanged: boolean;
  allocatedBudget: number;
  allocatedPct: number;
}

export interface QuadraticConsensusResult {
  proposals: ConsensusProposalResult[];
  voterCreditsUsed: number[];
  majorityDivergence: boolean;
  divergenceNote: string;
  theorems: TheoremStatus[];
}

"""Lean 4 proof generation: DeepSeek-Prover-V2 style pipeline with
Lean Copilot suggestions.

Pipeline: statement -> (retrieval of similar lemmas) -> candidate proofs ->
LeanFaithfulnessAuditor gate -> accept/reject. Also supports the
sub-goal decomposition style of Prover-V2 (V3-style recursive proving):
split the goal into subgoals, prove each, assemble.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from beyond_frontier.formal.lean_auditor import (
    DEFAULT_ALLOWED_AXIOMS,
    LeanFaithfulnessAuditor,
)

logger = logging.getLogger(__name__)


@dataclass
class ProofAttempt:
    statement: str
    proof_src: str
    success: bool
    audit_passed: bool = False
    method: str = "direct"          # direct | subgoal | copilot | retrieval
    subgoals: list[str] = field(default_factory=list)
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "statement": self.statement[:300],
            "success": self.success,
            "audit_passed": self.audit_passed,
            "method": self.method,
            "subgoals": self.subgoals,
            "detail": self.detail[:300],
        }


class LemmaRetriever:
    """TF-IDF-ish retrieval over a local lemma library."""

    def __init__(self, lemmas: Sequence[dict[str, str]] | None = None):
        self.lemmas = list(lemmas or [])
        self._df: dict[str, int] = {}
        for lem in self.lemmas:
            for w in self._tokens(lem.get("statement", "")):
                self._df[w] = self._df.get(w, 0) + 1

    @staticmethod
    def _tokens(s: str) -> set[str]:
        return set(re.findall(r"[a-zA-Z_][a-zA-Z0-9_']*", s.lower()))

    def add(self, name: str, statement: str, proof: str = "") -> None:
        self.lemmas.append({"name": name, "statement": statement, "proof": proof})
        for w in self._tokens(statement):
            self._df[w] = self._df.get(w, 0) + 1

    def search(self, query: str, k: int = 4) -> list[dict[str, str]]:
        q = self._tokens(query)
        if not q:
            return []
        scores = []
        N = max(len(self.lemmas), 1)
        for lem in self.lemmas:
            s = self._tokens(lem.get("statement", ""))
            overlap = q & s
            if not overlap:
                continue
            idf = sum(
                __import__("math").log((N + 1) / (self._df.get(w, 0) + 1)) + 1
                for w in overlap
            )
            scores.append((idf, lem))
        scores.sort(key=lambda t: t[0], reverse=True)
        return [lem for _, lem in scores[:k]]


class LeanProver:
    """Prover facade: direct proof search + subgoal decomposition + copilot
    suggestions, always gated by the faithfulness auditor."""

    def __init__(
        self,
        auditor: LeanFaithfulnessAuditor | None = None,
        retriever: LemmaRetriever | None = None,
        llm: Callable[[str], str] | None = None,
        allowed_axioms: Sequence[str] = DEFAULT_ALLOWED_AXIOMS,
        max_subgoals: int = 6,
    ):
        self.auditor = auditor or LeanFaithfulnessAuditor(allowed_axioms=allowed_axioms)
        self.retriever = retriever or LemmaRetriever()
        self.llm = llm
        self.max_subgoals = max_subgoals

    # -- strategies ----------------------------------------------------------
    @staticmethod
    def _wrap(statement: str, proof_body: str) -> str:
        return f"theorem auto_proof : {statement} := by\n{proof_body}"

    def prove_direct(self, nl_claim: str, statement: str) -> ProofAttempt:
        """Try deterministic tactic scripts first, then the LLM backend."""
        tactic_scripts = [
            "intro h\n  exact h",
            "intro h\n  simpa using h",
            "simp",
            "omega",
            "linarith",
            "aesop",
            "tauto",
            "exact fun h => h",
            "trivial",  # audited: flagged if the statement is not actually True
        ]
        for script in tactic_scripts:
            src = self._wrap(statement, "  " + script.replace("\n", "\n  "))
            ok, out, _axioms, _lean_ran = self.auditor.run_lean(src)
            if ok:
                report = self.auditor.audit(nl_claim, src, statement)
                return ProofAttempt(
                    statement=statement, proof_src=src, success=True,
                    audit_passed=report.passed, method="direct",
                    detail=script.splitlines()[0],
                )
        # LLM candidate generation (DeepSeek-Prover-V2 style few-shot)
        if self.llm is not None:
            prompt = self._prover_prompt(nl_claim, statement)
            draft = self.llm(prompt)
            src = self._wrap(statement, self._extract_body(draft))
            ok, _, _ax, _ran = self.auditor.run_lean(src)
            if ok:
                report = self.auditor.audit(nl_claim, src, statement)
                return ProofAttempt(
                    statement=statement, proof_src=src, success=True,
                    audit_passed=report.passed, method="direct",
                    detail="llm draft verified",
                )
        return ProofAttempt(statement, "", success=False, method="direct",
                            detail="no tactic/LLM proof verified")

    def prove_subgoals(
        self, nl_claim: str, statement: str
    ) -> ProofAttempt:
        """V3-style recursive decomposition: split `A → B` goals into A, B."""
        arrow = self._split_arrow(statement)
        if arrow is None:
            return ProofAttempt(statement, "", success=False, method="subgoal",
                                detail="statement not decomposable")
        hyp, concl = arrow
        sub_attempts = []
        for sub in (hyp, concl):
            att = self.prove_direct(f"subgoal of: {nl_claim}", sub)
            if not att.success:
                return ProofAttempt(
                    statement, "", success=False, method="subgoal",
                    subgoals=[hyp, concl],
                    detail=f"subgoal failed: {sub[:80]}",
                )
            sub_attempts.append(att)
        # Assemble: `intro h` proves A, then use the proven B tactic.
        body = "  intro h\n  " + sub_attempts[1].proof_src.split(":=", 1)[-1].strip()
        src = self._wrap(statement, body)
        ok, _, _ax, _ran = self.auditor.run_lean(src)
        report = self.auditor.audit(nl_claim, src, statement)
        return ProofAttempt(
            statement=statement, proof_src=src if ok else "",
            success=ok, audit_passed=report.passed and ok,
            method="subgoal", subgoals=[hyp, concl],
            detail="assembled from verified subgoals" if ok else "assembly failed",
        )

    def prove_with_retrieval(self, nl_claim: str, statement: str) -> ProofAttempt:
        """Retrieve similar proven lemmas as few-shot hints for the LLM."""
        hints = self.reverifier_hints(statement)
        if self.llm is not None and hints:
            prompt = self._prover_prompt(nl_claim, statement, hints=hints)
            draft = self.llm(prompt)
            src = self._wrap(statement, self._extract_body(draft))
            ok, _, _ax, _ran = self.auditor.run_lean(src)
            if ok:
                report = self.auditor.audit(nl_claim, src, statement)
                return ProofAttempt(
                    statement, src, True, report.passed, method="retrieval",
                    detail=f"{len(hints)} lemma hints",
                )
        return self.prove_direct(nl_claim, statement)

    def prove_with_copilot(self, nl_claim: str, statement: str) -> ProofAttempt:
        """Lean Copilot style: propose tactic completions, verify each."""
        proposals = [
            "apply And.intro",
            "constructor",
            "refine ⟨?_, ?_⟩",
            "rw [h]",
            "exact Nat.add_comm _ _",
            "exact le_refl _",
        ]
        for tac in proposals:
            src = self._wrap(statement, "  " + tac)
            ok, _, _ax, _ran = self.auditor.run_lean(src)
            if ok:
                report = self.auditor.audit(nl_claim, src, statement)
                return ProofAttempt(statement, src, True, report.passed,
                                    method="copilot", detail=tac)
        return self.prove_direct(nl_claim, statement)

    # -- orchestration -------------------------------------------------------
    def prove(self, nl_claim: str, statement: str) -> ProofAttempt:
        """Try strategies in order; every accepted proof must pass the audit."""
        for strategy in (
            self.prove_direct,
            self.prove_subgoals,
            self.prove_with_copilot,
            self.prove_with_retrieval,
        ):
            attempt = strategy(nl_claim, statement)
            if attempt.success and attempt.audit_passed:
                logger.info("proved via %s: %s", attempt.method, statement[:80])
                return attempt
            if attempt.success and not attempt.audit_passed:
                logger.warning(
                    "proof found but AUDIT REJECTED (%s): %s",
                    attempt.method, statement[:80],
                )
        return ProofAttempt(statement, "", success=False,
                            detail="all strategies exhausted")

    # -- helpers -------------------------------------------------------------
    def reverifier_hints(self, statement: str) -> list[dict[str, str]]:
        return self.retriever.search(statement, k=4)

    @staticmethod
    def _split_arrow(statement: str) -> tuple[str, str] | None:
        # split on top-level `→`
        depth = 0
        for i, ch in enumerate(statement):
            if ch in "(（⟨":
                depth += 1
            elif ch in ")）⟩":
                depth -= 1
            elif ch == "→" and depth == 0:
                return statement[:i].strip(), statement[i + 1 :].strip()
        return None

    @staticmethod
    def _extract_body(draft: str) -> str:
        m = re.search(r"```(?:lean)?\n(.*?)```", draft, re.DOTALL)
        if m:
            body = m.group(1)
            m2 = re.search(r":=\s*by\n(.*)", body, re.DOTALL)
            return (m2.group(1) if m2 else body).strip()
        if "by" in draft:
            return draft.split("by", 1)[1].strip() or "trivial"
        return draft.strip() or "trivial"

    @staticmethod
    def _prover_prompt(nl_claim: str, statement: str,
                       hints: Sequence[dict[str, str]] = ()) -> str:
        hint_block = "\n".join(
            f"- {h['name']}: {h['statement']}" for h in hints
        ) or "- (none)"
        return (
            "You are a Lean 4 proving engine. Prove the theorem with a "
            "complete tactic proof. No `sorry`.\n\n"
            f"Natural-language claim: {nl_claim}\n"
            f"Formal statement: {statement}\n"
            f"Relevant lemmas:\n{hint_block}\n\n"
            "Respond with a ```lean code block containing only the tactic "
            "proof body."
        )


def prove_batch(
    pairs: Sequence[dict[str, str]],
    llm: Callable[[str], str] | None = None,
    auditor: LeanFaithfulnessAuditor | None = None,
) -> dict[str, Any]:
    prover = LeanProver(llm=llm, auditor=auditor)
    attempts = [prover.prove(p["nl_claim"], p["statement"]) for p in pairs]
    proved = [a for a in attempts if a.success and a.audit_passed]
    return {
        "total": len(attempts),
        "proved": len(proved),
        "proved_and_audited": len(proved),
        "rate": round(len(proved) / max(len(attempts), 1), 4),
        "by_method": {
            m: sum(1 for a in proved if a.method == m)
            for m in {a.method for a in proved}
        },
        "attempts": [a.to_dict() for a in attempts],
    }

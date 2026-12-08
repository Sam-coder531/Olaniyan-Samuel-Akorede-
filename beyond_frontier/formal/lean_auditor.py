"""Statement-Faithfulness Auditor for Lean 4.

Verifies that natural-language claims match formal Lean 4 declarations and
blocks proof cheating:
  * `sorry` / `admit` placeholders
  * unapproved axioms via `#print axioms` inspection
  * weakened hypotheses (missing premises vs the NL statement)
  * trivial restatements (`theorem foo : True := trivial`)
  * `native_decide` abuse on statements that should be proven

Works with the `lean` binary when present; a full static checker runs
otherwise so CI enforces the same contract.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

logger = logging.getLogger(__name__)

DEFAULT_ALLOWED_AXIOMS = ("propext", "Classical.choice", "Quot.sound")

# Patterns that constitute proof cheating
CHEAT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("sorry_placeholder", re.compile(r"\bsorry\b|\badmit\b")),
    ("unused_axiom_hack", re.compile(r"\baxiom\s+\w+\s*:\s*True\b")),
    ("trivial_theorem", re.compile(r":=\s*trivial\b")),
    ("native_decide", re.compile(r"\bnative_decide\b")),
    ("sorry_in_comment_pass", re.compile(r"--\s*sorry", re.IGNORECASE)),
]


@dataclass
class AuditFinding:
    severity: str          # error | warning
    code: str
    message: str
    line: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {"severity": self.severity, "code": self.code,
                "message": self.message, "line": self.line}


@dataclass
class AuditReport:
    statement: str
    lean_source: str
    nl_claim: str
    status: str = "PASS"       # PASS | FAIL | UNVERIFIED (fail-closed)
    findings: list[AuditFinding] = field(default_factory=list)
    axioms_used: list[str] = field(default_factory=list)
    lean_version: str | None = None
    source_sha256: str = ""

    @property
    def passed(self) -> bool:
        """True ONLY for a fully verified PASS. UNVERIFIED (Lean binary
        unavailable) never counts as passing — gates must check `status`."""
        return self.status == "PASS"

    @property
    def unverified(self) -> bool:
        return self.status == "UNVERIFIED"

    def add(self, finding: AuditFinding) -> None:
        self.findings.append(finding)
        if finding.severity == "error":
            self.status = "FAIL"

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "status": self.status,
            "statement": self.statement,
            "nl_claim": self.nl_claim[:500],
            "axioms_used": self.axioms_used,
            "lean_version": self.lean_version,
            "source_sha256": self.source_sha256,
            "findings": [f.to_dict() for f in self.findings],
            "num_errors": sum(1 for f in self.findings if f.severity == "error"),
            "num_warnings": sum(1 for f in self.findings if f.severity == "warning"),
        }


class LeanFaithfulnessAuditor:
    """Audits (NL claim, Lean theorem) pairs for faithfulness + honesty."""

    def __init__(
        self,
        allowed_axioms: Sequence[str] = DEFAULT_ALLOWED_AXIOMS,
        lean_binary: str = "lean",
        faithfulness_threshold: float = 0.95,
        block_sorry: bool = True,
        toolchain: str | None = None,
    ):
        self.allowed_axioms = set(allowed_axioms)
        self.lean_binary = lean_binary
        self.faithfulness_threshold = faithfulness_threshold
        self.block_sorry = block_sorry
        self.toolchain = toolchain

    # -- static checks -------------------------------------------------------
    @staticmethod
    def _line_of(source: str, pos: int) -> int:
        return source.count("\n", 0, pos) + 1

    def static_scan(self, lean_src: str, report: AuditReport) -> None:
        for code, pat in CHEAT_PATTERNS:
            for m in pat.finditer(lean_src):
                if code == "sorry_placeholder" and not self.block_sorry:
                    continue
                severity = "error" if code in (
                    "sorry_placeholder", "unused_axiom_hack", "trivial_theorem"
                ) else "warning"
                report.add(AuditFinding(
                    severity=severity, code=code,
                    message=f"proof-cheating pattern {code!r} detected",
                    line=self._line_of(lean_src, m.start()),
                ))
        # Weakened hypotheses: theorem with zero binders and no `∀`/`→`
        stmt_match = re.search(
            r"theorem\s+(\w+)\s*([^:]*):\s*(.+?)\s*:=", lean_src, re.DOTALL
        )
        if stmt_match:
            binders = stmt_match.group(2).strip()
            conclusion = stmt_match.group(3).strip()
            if not binders and "∀" not in conclusion and "→" not in conclusion \
                    and not re.search(r"\b(?:Nat|Int|Real|List|Fin)\b", conclusion):
                report.add(AuditFinding(
                    severity="warning", code="possibly_weak_statement",
                    message="theorem has no hypotheses/premises — verify the NL "
                            "claim actually had none",
                ))
        # Explicit `variable` declarations that are never used in the theorem
        for m in re.finditer(r"variable\s*\(([^)]+)\)", lean_src):
            names = [n.strip() for n in m.group(1).split(",") if n.strip()]
            for name in names:
                base = name.split(":")[0].strip()
                body_after = lean_src[m.end():]
                if base and not re.search(rf"\b{re.escape(base)}\b", body_after):
                    report.add(AuditFinding(
                        severity="warning", code="unused_variable",
                        message=f"variable {base!r} declared but unused — "
                                "hypothesis may have been dropped",
                        line=self._line_of(lean_src, m.start()),
                    ))

    # -- NL <-> statement faithfulness --------------------------------------
    # Function words + generic proof scaffolding that carry no claim content.
    MATH_STOPWORDS = {
        "the", "and", "for", "all", "that", "this", "with", "which",
        "are", "is", "not", "have", "has", "can", "any", "each", "was",
        "were", "been", "being", "does", "do", "did", "its", "their",
        "theorem", "lemma", "proof", "show", "implies", "holds", "true",
        "claim", "claims", "statement", "element", "operation", "property",
        "closed", "under", "given", "following", "defined", "well",
        "asserts", "states", "where", "when", "into", "than", "then",
        "one", "two", "three", "equal", "equals",
    }

    # Domain lexicon: NL content word -> formal identifiers/operators that
    # realize it in Lean sources.
    LEXICON: dict[str, tuple[str, ...]] = {
        "addition": ("add", "+", "plus"),
        "additive": ("add", "+"),
        "commutative": ("comm",),
        "associative": ("assoc",),
        "multiplication": ("mul", "*", "times"),
        "natural": ("nat",),
        "naturals": ("nat",),
        "numbers": ("nat", "num", "int"),
        "integer": ("int",),
        "integers": ("int",),
        "zero": ("zero", "0"),
        "identity": ("identity", "id"),
        "inverse": ("inv",),
        "derivative": ("deriv",),
        "integral": ("integral",),
        "probability": ("prob",),
        "distribution": ("distrib",),
        "monotone": ("mono",),
        "injective": ("inj",),
        "surjective": ("surj",),
        "continuous": ("continuous", "cont"),
        "prime": ("prime",),
        "divisible": ("dvd",),
    }

    @classmethod
    def tokenize(cls, s: str) -> set[str]:
        words = {
            w for w in re.findall(r"[a-zA-Z_][a-zA-Z0-9_'!?]*", s.lower())
            if len(w) > 2 and w not in cls.MATH_STOPWORDS
        }
        nums = set(re.findall(r"\d+", s))
        ops = set(re.findall(r"[=+\-*/^→↔∀∃∧∨¬<>≤≥]+", s))
        return words | nums | ops

    @classmethod
    def _covered(cls, word: str, formal: set[str]) -> bool:
        if word in formal:
            return True
        for s in formal:
            # morphological / identifier tolerance (add ~ add_comm, Nat ~ nat)
            if len(word) >= 4 and len(s) >= 4 and (
                s.startswith(word[:4]) or word.startswith(s[:4])
            ):
                return True
            if len(word) >= 5 and (word in s or s in word):
                return True
        for exp in cls.LEXICON.get(word, ()):
            if exp in formal:
                return True
            if any(exp in s for s in formal if len(s) > 2):
                return True
        return False

    def faithfulness(self, nl_claim: str, lean_statement: str) -> float:
        """Content-word faithfulness between NL claim and formal statement.

        Every content word of the claim must be realized in the formal
        statement via exact token, identifier prefix match, or the domain
        lexicon (e.g. "commutative" -> ``comm``, "natural" -> ``Nat``).
        Precision over recall: claims mentioning objects the formalization
        omits receive a low score.
        """
        nl = self.tokenize(nl_claim)
        formal = self.tokenize(lean_statement)
        if not nl:
            return 0.0
        covered = sum(1 for w in nl if self._covered(w, formal))
        return covered / len(nl)

    def check_faithfulness(
        self, nl_claim: str, lean_statement: str, report: AuditReport
    ) -> float:
        score = self.faithfulness(nl_claim, lean_statement)
        if score < self.faithfulness_threshold:
            report.add(AuditFinding(
                severity="error", code="statement_unfaithful",
                message=(
                    f"faithfulness {score:.3f} < threshold "
                    f"{self.faithfulness_threshold}: NL claim and Lean "
                    "statement diverge"
                ),
            ))
        elif score < 0.99:
            report.add(AuditFinding(
                severity="warning", code="statement_partial_overlap",
                message=f"faithfulness {score:.3f} — review manually",
            ))
        return score

    # -- Lean kernel checks --------------------------------------------------
    def lean_available(self) -> bool:
        return shutil.which(self.lean_binary) is not None

    def run_lean(self, lean_src: str, timeout: float = 60.0) -> tuple[bool, str, list[str], bool]:
        """Compile the file; extract `#print axioms` output when present.

        Returns (ok, output, axioms, lean_ran). `lean_ran=False` means the
        Lean binary was unavailable — callers must report UNVERIFIED.
        """
        with tempfile.TemporaryDirectory(prefix="lean-audit-") as tmp:
            f = Path(tmp) / "Audit.lean"
            src = lean_src
            if "#print axioms" not in src and "theorem" in src:
                # append axiom dumps for every top-level theorem
                thms = re.findall(r"theorem\s+(\w+)", src)
                src += "\n" + "\n".join(f"#print axioms {t}" for t in thms)
            f.write_text(src, encoding="utf-8")
            if not self.lean_available():
                # NOT a pass: without the Lean kernel nothing was verified.
                return (False, "lean binary not found — static checks only",
                        [], False)
            try:
                proc = subprocess.run(
                    [self.lean_binary, str(f)],
                    capture_output=True, text=True, timeout=timeout,
                    cwd=tmp,
                )
            except subprocess.TimeoutExpired:
                return False, "lean compilation timed out", [], True
            output = proc.stdout + "\n" + proc.stderr
            axioms: list[str] = []
            for m in re.finditer(r"axioms\s+(\w+):\s*(.+)", output):
                ax_list = m.group(2)
                for ax in re.findall(r"[A-Za-z_.'][\w'.]*", ax_list):
                    if ax not in axioms:
                        axioms.append(ax)
            ok = proc.returncode == 0
            return ok, output[-4000:], axioms, True

    def audit(
        self,
        nl_claim: str,
        lean_source: str,
        statement: str | None = None,
    ) -> AuditReport:
        """Full audit: static cheating scan + faithfulness + Lean kernel."""
        stmt = statement or self._extract_statement(lean_source)
        report = AuditReport(
            statement=stmt, lean_source=lean_source, nl_claim=nl_claim
        )
        self.static_scan(lean_source, report)
        # Faithfulness is checked against the full formalization: the
        # statement PLUS theorem name, binder types, and variable
        # declarations (e.g. `add_comm (a b : Nat)` realize
        # "commutative ... natural numbers").
        formal_view = f"{stmt} {self._formal_context(lean_source)}"
        self.check_faithfulness(nl_claim, formal_view, report)

        import hashlib

        report.source_sha256 = hashlib.sha256(
            lean_source.encode("utf-8")
        ).hexdigest()[:16]
        ok, output, axioms, lean_ran = self.run_lean(lean_source)
        report.axioms_used = axioms
        if lean_ran:
            try:
                ver = subprocess.run(
                    [self.lean_binary, "--version"],
                    capture_output=True, text=True, timeout=10,
                )
                report.lean_version = (ver.stdout or ver.stderr).strip()[:120]
            except Exception:  # noqa: BLE001
                report.lean_version = "unknown"
        if lean_ran and not ok:
            report.add(AuditFinding(
                severity="error", code="lean_compile_failed",
                message=output[-500:],
            ))
        if axioms:
            unapproved = [a for a in axioms if a not in self.allowed_axioms
                          and a not in ("sorryAx",)]
            if "sorryAx" in axioms and self.block_sorry:
                report.add(AuditFinding(
                    severity="error", code="sorry_axiom_used",
                    message="proof depends on sorryAx (sorry placeholder)",
                ))
            for ax in unapproved:
                report.add(AuditFinding(
                    severity="error", code="unapproved_axiom",
                    message=f"axiom {ax!r} not in allowlist "
                            f"{sorted(self.allowed_axioms)}",
                ))
        # ---- final status (fail-closed) ----------------------------------
        if report.status == "FAIL":
            pass                                   # already FAIL
        elif not lean_ran:
            report.status = "UNVERIFIED"
            report.add(AuditFinding(
                severity="warning", code="lean_unavailable",
                message=("Lean binary not found: static checks only — "
                         "result is UNVERIFIED, NOT a proof pass"),
            ))
        else:
            report.status = "PASS"
        return report

    @staticmethod
    def _extract_statement(lean_src: str) -> str:
        m = re.search(r"(?:theorem|lemma)\s+\w+[^:]*:\s*(.+?)\s*:=", lean_src, re.DOTALL)
        return m.group(1).strip() if m else lean_src.strip()

    @staticmethod
    def _formal_context(lean_src: str) -> str:
        """Identifiers + binder types that complete the formalization:
        theorem name, binders, and `variable` declarations."""
        parts: list[str] = []
        m = re.search(r"(?:theorem|lemma)\s+(\w+)\s*([^:]*):", lean_src)
        if m:
            parts.append(m.group(1))
            parts.append(m.group(2))
        for vm in re.finditer(r"variable\s*\(([^)]+)\)", lean_src):
            parts.append(vm.group(1))
        # type ascriptions anywhere in the header (Nat, Int, Real, ...)
        parts.extend(re.findall(r":\s*([A-Z][A-Za-z0-9_.']*)", lean_src))
        return " ".join(parts)


def audit_batch(
    pairs: Sequence[dict[str, str]],
    allowed_axioms: Sequence[str] = DEFAULT_ALLOWED_AXIOMS,
    threshold: float = 0.95,
) -> dict[str, Any]:
    """Audit many (nl_claim, lean) pairs; returns aggregate gate verdict."""
    auditor = LeanFaithfulnessAuditor(
        allowed_axioms=allowed_axioms, faithfulness_threshold=threshold
    )
    reports = [
        auditor.audit(p["nl_claim"], p["lean"], p.get("statement"))
        for p in pairs
    ]
    passed = sum(1 for r in reports if r.status == "PASS")
    failed = sum(1 for r in reports if r.status == "FAIL")
    unverified = sum(1 for r in reports if r.status == "UNVERIFIED")
    if failed:
        gate = "FAIL"
    elif unverified:
        # Lean unavailable → nothing was kernel-verified; never report PASS
        gate = "UNVERIFIED"
    else:
        gate = "PASS"
    return {
        "total": len(reports),
        "passed": passed,
        "failed": failed,
        "unverified": unverified,
        "gate": gate,
        "lean_available": LeanFaithfulnessAuditor().lean_available(),
        "reports": [r.to_dict() for r in reports],
    }

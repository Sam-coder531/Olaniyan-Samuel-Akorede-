"""Deterministic reward verifiers for RLVR.

  * MathVerifyReward     — symbolic math checking (math-verify compatible:
                           boxed-answer extraction, equivalence via
                           normalization + optional sympy).
  * CodeUnitTestReward   — sandboxed compiler + unit-test runner.
  * EnvironmentReward    — environment state checkers for tool/GUI tasks.
  * AgentStateReward     — Prime Verifiers V1 style container state checks.
All rewards are deterministic, range [0, 1], and emit an audit record used
by the reward-hacking detector.
"""

from __future__ import annotations

import json
import logging
import math
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

logger = logging.getLogger(__name__)

FINAL_ANSWER_RE = re.compile(
    r"(?:final answer|answer is|therefore)\s*[:\s]*\$?([^$\n]+?)\$?\s*$",
    re.IGNORECASE | re.MULTILINE,
)


@dataclass
class RewardResult:
    reward: float
    verifier: str
    passed: bool
    detail: str = ""
    audit: dict[str, Any] = field(default_factory=dict)


def extract_boxed(text: str) -> list[str]:
    """Balanced-brace extraction of ``\\boxed{...}`` (handles nested braces
    like ``\\boxed{\\frac{1}{2}}``)."""
    key = "\\boxed{"
    out: list[str] = []
    start = 0
    while True:
        i = text.find(key, start)
        if i < 0:
            return out
        j = i + len(key)
        depth = 1
        k = j
        while k < len(text) and depth > 0:
            if text[k] == "{":
                depth += 1
            elif text[k] == "}":
                depth -= 1
            k += 1
        if depth == 0:
            out.append(text[j : k - 1])
            start = k
        else:
            return out


def extract_answer(text: str) -> str:
    """Pull the final answer from CoT text: boxed > 'final answer' > last line."""
    boxes = extract_boxed(text)
    if boxes:
        return boxes[-1].strip()
    finals = FINAL_ANSWER_RE.findall(text)
    if finals:
        return finals[-1].strip()
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def _normalize_math(s: str) -> str:
    s = s.strip().lower().replace(",", "").replace("$", "")
    s = s.replace("\\left", "").replace("\\right", "")
    s = re.sub(r"\s+", "", s)
    # unify common representations
    s = s.replace("·", "*").replace("×", "*").replace("÷", "/")
    s = s.replace("−", "-")
    # strip trailing periods / units noise
    s = s.rstrip(".")
    return s


def math_equivalent(pred: str, gold: str) -> bool:
    """Deterministic equivalence: normalized string match, numeric tolerance,
    then optional symbolic comparison via sympy when available."""
    p, g = _normalize_math(pred), _normalize_math(gold)
    if not p or not g:
        return False
    if p == g:
        return True

    def to_float(x: str) -> float | None:
        """Parse decimals, fractions a/b, and plain integers."""
        try:
            return float(x)
        except ValueError:
            pass
        m = re.fullmatch(r"(-?\d+)\s*/\s*(\d+)", x)
        if m and int(m.group(2)) != 0:
            return int(m.group(1)) / int(m.group(2))
        return None

    pf, gf = to_float(p), to_float(g)
    if pf is not None and gf is not None and math.isclose(pf, gf, rel_tol=1e-6,
                                                          abs_tol=1e-9):
        return True
    try:
        import sympy  # type: ignore

        diff = sympy.simplify(sympy.sympify(p) - sympy.sympify(g))
        return diff == 0
    except Exception:
        return False


class RewardVerifier(ABC):
    name: str = "base"

    @abstractmethod
    def __call__(self, completion: str, ground_truth: str, **kwargs: Any) -> RewardResult: ...


class MathVerifyReward(RewardVerifier):
    """Symbolic math verification (Math-Verify style)."""

    name = "math_verify"

    def __init__(self, partial_credit: bool = False):
        self.partial_credit = partial_credit

    def __call__(self, completion: str, ground_truth: str, **kwargs: Any) -> RewardResult:
        pred = extract_answer(completion)
        eq = math_equivalent(pred, ground_truth)
        reward = 1.0 if eq else 0.0
        if not eq and self.partial_credit:
            # numeric closeness gives partial signal
            try:
                if math.isclose(float(pred), float(ground_truth), rel_tol=0.01):
                    reward = 0.5
            except ValueError:
                reward = 0.0
        return RewardResult(
            reward=reward,
            verifier=self.name,
            passed=eq,
            detail=f"pred={pred[:80]!r} gold={ground_truth[:80]!r}",
            audit={"pred": pred, "gold": ground_truth, "equivalent": eq},
        )


class CodeUnitTestReward(RewardVerifier):
    """Sandboxed compiler + unit-test runner for code completions.

    ``test_cases``: list of {"input": str, "expected": str} compared against
    the program's stdout, or a single ``assert_src`` run directly.
    """

    name = "sandboxed_unit_tests"

    def __init__(self, sandbox: Any, timeout_s: float = 10.0, language: str = "python"):
        self.sandbox = sandbox
        self.timeout_s = timeout_s
        self.language = language

    @staticmethod
    def extract_code(completion: str, language: str = "python") -> str:
        fence = re.findall(rf"```{language}?\n(.*?)```", completion, re.DOTALL)
        if fence:
            return fence[-1]
        return completion

    def __call__(
        self,
        completion: str,
        ground_truth: str = "",
        test_cases: Sequence[dict[str, Any]] | None = None,
        assert_src: str | None = None,
        **kwargs: Any,
    ) -> RewardResult:
        code = self.extract_code(completion, self.language)
        if self.language != "python":
            return RewardResult(0.0, self.name, False,
                                f"language {self.language} not wired")

        harness_parts = [code, ""]
        if assert_src:
            harness_parts.append(assert_src)
        elif test_cases:
            harness_parts.append("import sys")
            harness_parts.append("results = []")
            for i, tc in enumerate(test_cases):
                harness_parts.append(
                    f"_in = {json.dumps(tc['input'])}\n"
                    f"import io as _io, contextlib as _c\n"
                    f"_buf = _io.StringIO()\n"
                    f"with _c.redirect_stdout(_buf):\n"
                    f"    _fn = globals().get('solve') or globals().get('main')\n"
                    f"    _r = _fn(_in) if _fn else None\n"
                    f"out = _buf.getvalue().strip() if _buf.getvalue().strip() else str(_r)\n"
                    f"results.append(out.strip() == {json.dumps(str(tc['expected']))})"
                )
            harness_parts.append("print('PASS' if all(results) else 'FAIL', results)")
        else:
            return RewardResult(0.0, self.name, False, "no tests provided")

        src = "\n".join(harness_parts)
        if not hasattr(self.sandbox, "run"):
            return RewardResult(0.0, self.name, False, "sandbox unavailable")
        result = self.sandbox.run(["python3", "-c", src])
        passed = result.ok and "PASS" in result.stdout and "FAIL" not in result.stdout
        return RewardResult(
            reward=1.0 if passed else 0.0,
            verifier=self.name,
            passed=passed,
            detail=result.stdout[-200:] or result.stderr[-200:],
            audit={"exit_code": result.exit_code, "timed_out": result.timed_out,
                   "runtime": result.runtime},
        )


class EnvironmentReward(RewardVerifier):
    """Environment state checker for tool/GUI tasks.

    The task provides a ``check_state(observation) -> bool`` callable (or a
    JSON "goal spec" compared against the final observation dict).
    """

    name = "environment_state_checker"

    def __init__(self, checkers: dict[str, Callable[[Any], bool]] | None = None):
        self.checkers = checkers or {}

    def __call__(
        self,
        completion: str,
        ground_truth: str = "",
        observation: Any = None,
        goal: dict[str, Any] | None = None,
        task_id: str = "",
        **kwargs: Any,
    ) -> RewardResult:
        if task_id in self.checkers:
            ok = self.checkers[task_id](observation)
            return RewardResult(float(ok), self.name, bool(ok),
                                detail=f"checker:{task_id}")
        if goal and isinstance(observation, dict):
            mismatches = []
            for key, expected in goal.items():
                actual = observation.get(key)
                if actual != expected:
                    mismatches.append(f"{key}: {actual!r} != {expected!r}")
            ok = not mismatches
            return RewardResult(
                float(ok), self.name, ok,
                detail="; ".join(mismatches[:5]) or "goal satisfied",
                audit={"goal": goal, "mismatches": mismatches},
            )
        return RewardResult(0.0, self.name, False, "no goal/checker provided")


class AgentContainerReward(RewardVerifier):
    """Prime Verifiers V1 style: run task script inside its container image
    and read the verifier's JSON verdict."""

    name = "prime_verifiers_v1"

    def __init__(self, sandbox: Any, verifier_dir: str = "/var/lib/frontier/verifiers"):
        self.sandbox = sandbox
        self.verifier_dir = verifier_dir

    def __call__(
        self,
        completion: str,
        ground_truth: str = "",
        task_id: str = "",
        image: str = "",
        **kwargs: Any,
    ) -> RewardResult:
        if not task_id or not image:
            return RewardResult(0.0, self.name, False, "task_id/image required")
        # SECURITY: arg-based execution only. The untrusted completion
        # travels via stdin — never interpolated into a shell string
        # (the previous `bash -c "... <<< {completion}"` allowed shell
        # injection through quotes/`$(...)` in model output).
        argv = [
            "timeout", "60",
            "python", "/verifier/verify.py",
            "--task", str(task_id),
            "--submission", "/dev/stdin",
        ]
        result = self.sandbox.run(argv, cwd="/task", stdin=completion)
        try:
            verdict = json.loads(result.stdout.strip().splitlines()[-1])
            ok = bool(verdict.get("passed", False))
            return RewardResult(float(ok), self.name, ok,
                                detail=str(verdict.get("message", "")),
                                audit=verdict)
        except (json.JSONDecodeError, IndexError):
            return RewardResult(0.0, self.name, False,
                                detail=result.stderr[-200:],
                                audit={"exit": result.exit_code})


def build_reward_suite(
    reward_cfg: dict[str, Any], sandbox: Any
) -> dict[str, RewardVerifier]:
    """Instantiate the verifiers named in the tier YAML `reward:` block."""
    suite: dict[str, RewardVerifier] = {}
    for key, val in (reward_cfg or {}).items():
        if val == "math_verify":
            suite["math"] = MathVerifyReward()
        elif val == "sandboxed_unit_tests":
            suite["code"] = CodeUnitTestReward(sandbox)
        elif val in ("environment_state_checker", "os_atlas_env_checker",
                     "agentsafe_state_checker"):
            suite[key] = EnvironmentReward()
        elif val == "prime_verifiers_v1":
            suite["agent"] = AgentContainerReward(sandbox)
        else:
            logger.warning("unknown reward type %s=%s — skipped", key, val)
    return suite

"""Agentic training environment loaders.

Registry + loaders for hardware-isolated RL task suites:
  * Prime Intellect Verifiers V1  — 365k+ tasks, ~135k containers
  * SWE-smith                    — repo-level software engineering
  * APIGen-MT-5k / ToolACE / General Agent — multi-turn tool/API calling
  * OS-Atlas / AgentNet / FigmaTrace / UI-TARS — GUI grounding & OS control

CONTAMINATION EXCLUSION: `OSWorld-Verified` traces are explicitly refused so
benchmark integrity for OSWorld 2.0 in `evals/` is preserved.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Sequence

logger = logging.getLogger(__name__)

# Suites whose traces are banned from training (benchmark contamination).
FORBIDDEN_SOURCES = {"osworld_verified", "osworld-verified", "osworld2_verified"}


@dataclass
class AgenticTask:
    task_id: str
    suite: str
    prompt: str
    type: str                       # swe | tool | gui | verifier
    image: str = ""                 # container/sandbox image
    goal: dict[str, Any] = field(default_factory=dict)
    verifier_kwargs: dict[str, Any] = field(default_factory=dict)
    max_turns: int = 10
    meta: dict[str, Any] = field(default_factory=dict)


SUITE_REGISTRY: dict[str, dict[str, Any]] = {
    "prime_verifiers_v1": {
        "path": "data/envs/prime_verifiers_v1.jsonl",
        "type": "verifier",
        "expected_tasks": 365_000,
        "expected_containers": 135_000,
        "license": "MIT",
    },
    "swe_smith": {
        "path": "data/envs/swe_smith.jsonl",
        "type": "swe",
        "license": "Apache-2.0",
    },
    "apigen_mt_5k": {
        "path": "data/envs/apigen_mt_5k.jsonl",
        "type": "tool",
        "license": "Apache-2.0",
    },
    "toolace": {
        "path": "data/envs/toolace.jsonl",
        "type": "tool",
        "license": "Apache-2.0",
    },
    "general_agent": {
        "path": "data/envs/general_agent.jsonl",
        "type": "tool",
        "license": "Apache-2.0",
    },
    "os_atlas": {
        "path": "data/envs/os_atlas.jsonl",
        "type": "gui",
        "license": "Apache-2.0",
        "excludes": ["osworld_verified"],
    },
    "agentnet": {
        "path": "data/envs/agentnet.jsonl",
        "type": "gui",
        "license": "MIT",
    },
    "figmatrace": {
        "path": "data/envs/figmatrace.jsonl",
        "type": "gui",
        "license": "MIT",
    },
    "ui_tars": {
        "path": "data/envs/ui_tars.jsonl",
        "type": "gui",
        "license": "MIT",
    },
}


def assert_no_benchmark_leak(tasks: Sequence[AgenticTask]) -> list[str]:
    """Return violations if any task derives from a banned source."""
    violations = []
    for t in tasks:
        src = str(t.meta.get("source", "")).lower()
        if src in FORBIDDEN_SOURCES or "osworld" in src and "verified" in src:
            violations.append(f"{t.task_id}: source {src!r} is benchmark-excluded")
        for tag in t.meta.get("tags", []):
            if str(tag).lower() in FORBIDDEN_SOURCES:
                violations.append(f"{t.task_id}: tag {tag!r} is benchmark-excluded")
    return violations


def load_suite(
    name: str, path: str | Path | None = None, limit: int | None = None
) -> list[AgenticTask]:
    if name not in SUITE_REGISTRY:
        raise KeyError(f"Unknown suite {name!r}; known: {sorted(SUITE_REGISTRY)}")
    spec = SUITE_REGISTRY[name]
    p = Path(path or spec["path"])
    if not p.exists():
        logger.warning("Suite file missing: %s (returning empty)", p)
        return []
    tasks: list[AgenticTask] = []
    with open(p, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError:
                continue
            task = AgenticTask(
                task_id=str(raw.get("id", f"{name}:{len(tasks)}")),
                suite=name,
                prompt=str(raw.get("prompt", raw.get("instruction", ""))),
                type=str(raw.get("type", spec["type"])),
                image=str(raw.get("image", "")),
                goal=raw.get("goal", {}) if isinstance(raw.get("goal"), dict) else {},
                verifier_kwargs=raw.get("verifier_kwargs", {})
                if isinstance(raw.get("verifier_kwargs"), dict) else {},
                max_turns=int(raw.get("max_turns", 10)),
                meta={"source": name, **{k: v for k, v in raw.items()
                                         if k not in ("prompt", "instruction")}},
            )
            if not task.prompt:
                continue
            tasks.append(task)
            if limit and len(tasks) >= limit:
                break
    # Suite-level exclusion check
    for banned in spec.get("excludes", []):
        before = len(tasks)
        tasks = [t for t in tasks if t.meta.get("source") != banned]
        if len(tasks) != before:
            logger.warning("dropped %d banned-source tasks from %s", before - len(tasks), name)
    violations = assert_no_benchmark_leak(tasks)
    if violations:
        raise RuntimeError(
            "Benchmark contamination detected in training suite:\n"
            + "\n".join(violations[:20])
        )
    return tasks


def load_mixture(
    suites: Sequence[str], limits: dict[str, int] | None = None
) -> Iterator[AgenticTask]:
    """Round-robin over suites for balanced agentic SFT/RL mixtures."""
    limits = limits or {}
    streams = {
        s: iter(load_suite(s, limit=limits.get(s))) for s in suites
    }
    active = dict(streams)
    while active:
        for name in list(active):
            try:
                yield next(active[name])
            except StopIteration:
                active.pop(name, None)


def write_suite(tasks: Sequence[AgenticTask], path: str | Path) -> int:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(p, "w", encoding="utf-8") as fh:
        for t in tasks:
            fh.write(json.dumps({
                "id": t.task_id, "suite": t.suite, "prompt": t.prompt,
                "type": t.type, "image": t.image, "goal": t.goal,
                "verifier_kwargs": t.verifier_kwargs, "max_turns": t.max_turns,
                "meta": t.meta,
            }, ensure_ascii=False) + "\n")
            n += 1
    return n


def suite_catalog() -> dict[str, Any]:
    return {
        name: {**spec, "exists": Path(spec["path"]).exists()}
        for name, spec in SUITE_REGISTRY.items()
    }

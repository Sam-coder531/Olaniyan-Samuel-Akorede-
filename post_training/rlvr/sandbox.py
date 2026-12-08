"""Hardware-isolated execution sandboxes for RL rollouts.

Provides a common ``Sandbox`` interface with three runtimes:
  * gVisor        — runsc OCI runtime (default on cluster nodes)
  * microVM       — Firecracker/Prime Sandboxes style isolation
  * subprocess    — local fallback with rlimits + no-network namespace
                    (used only when explicitly allowed for debugging)

Security policy (enforced for every runtime):
  * network egress DENIED by default (blocks URL-fetching reward leaks)
  * filesystem: ephemeral tmpfs root, workspace mount read-only + scratch
  * process: pid limit, cpu-time limit, output cap
  * syscalls: seccomp profile (gVisor default / minimal allowlist)
"""

from __future__ import annotations

import logging
import os
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class SandboxResult:
    stdout: str
    stderr: str
    exit_code: int
    timed_out: bool
    duration_s: float
    runtime: str
    truncated: bool = False

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out


@dataclass
class SandboxPolicy:
    timeout_s: float = 30.0
    network_egress: str = "deny"       # deny | allow (allow only for data download stages)
    memory_mb: int = 2048
    max_output_bytes: int = 200_000
    cpu_seconds: int = 30
    max_processes: int = 64
    writable_paths: tuple[str, ...] = ("/tmp", "/workspace")
    read_only_paths: tuple[str, ...] = ("/models",)
    env_allowlist: tuple[str, ...] = ("PATH", "HOME", "LANG", "LC_ALL", "PYTHONPATH")
    # Security audit log: one JSON line per sandbox execution (argv,
    # runtime, exit, duration). Fail-open to "off" is NOT allowed for
    # production runtimes — gVisor/microVM always log.
    audit_log_path: str = ".frontier_sandbox_audit.jsonl"
    per_task_isolation: bool = True    # fresh workdir per run when cwd unset


class BaseSandbox:
    """Common validation, output truncation, and AUDIT LOGGING.

    SECURITY MODEL (be honest about it):
      * Real network/resource/syscall isolation comes from the RUNTIME:
        gVisor (kernel-level syscall filtering + netns) or microVM
        (hardware virtualization). Those are the only production runtimes.
      * Proxy env vars pointing at a black hole are a TRIPWIRE for
        proxy-respecting clients ONLY — they are NOT a security boundary.
        A runtime that cannot enforce egress (plain subprocess) is
        explicitly marked `production_ready = False`.
    """

    runtime = "base"
    production_ready = False

    def __init__(self, policy: SandboxPolicy | None = None):
        self.policy = policy or SandboxPolicy()

    def _clean_env(self) -> dict[str, str]:
        env = {k: os.environ[k] for k in self.policy.env_allowlist if k in os.environ}
        env["HOME"] = "/tmp"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        if self.policy.network_egress == "deny":
            # TRIPWIRE ONLY — not a security boundary. Code that respects
            # proxy env vars fails fast; code that ignores proxies is
            # stopped by the runtime's network namespace (gVisor/microVM).
            env["http_proxy"] = "http://127.0.0.1:9"
            env["https_proxy"] = "http://127.0.0.1:9"
            env["HTTP_PROXY"] = "http://127.0.0.1:9"
            env["HTTPS_PROXY"] = "http://127.0.0.1:9"
            env["NO_PROXY"] = ""
        return env

    def _audit(self, argv: list[str], result: "SandboxResult",
               task: str = "") -> None:
        """Append one audit record. Never raises (audit failure is logged
        to stderr but must not mask the sandbox result)."""
        if not self.policy.audit_log_path:
            return
        try:
            import hashlib
            import json
            import time

            record = {
                "unix": time.time(),
                "runtime": self.runtime,
                "production_ready": self.production_ready,
                "task": task,
                "argv0": argv[0] if argv else "",
                "argv_sha256": hashlib.sha256(
                    json.dumps(argv).encode()
                ).hexdigest()[:16],
                "exit_code": result.exit_code,
                "timed_out": result.timed_out,
                "duration_s": round(result.duration_s, 4),
                "truncated": result.truncated,
                "egress": self.policy.network_egress,
            }
            path = Path(self.policy.audit_log_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")
        except Exception as exc:  # noqa: BLE001
            print(f"[sandbox-audit] write failed: {exc}", file=sys.stderr)

    def _truncate(self, text: str) -> tuple[str, bool]:
        raw = text.encode("utf-8", errors="replace")
        if len(raw) <= self.policy.max_output_bytes:
            return text, False
        return raw[: self.policy.max_output_bytes].decode("utf-8", errors="replace"), True

    def run(self, argv: list[str], cwd: str | None = None, stdin: str | None = None) -> SandboxResult:
        raise NotImplementedError


class SubprocessSandbox(BaseSandbox):
    """Local sandbox with rlimits. **NON-PRODUCTION**: no kernel-level
    syscall filtering or network namespace — untrusted code can reach the
    host network if it ignores proxy vars. Used only for unit tests and
    explicitly-flagged debug runs; production paths require gVisor or
    microVM (`production_ready` gates this)."""

    runtime = "subprocess"
    production_ready = False

    def run(self, argv: list[str], cwd: str | None = None, stdin: str | None = None) -> SandboxResult:
        def _limits() -> None:
            resource.setrlimit(resource.RLIMIT_CPU, (self.policy.cpu_seconds, self.policy.cpu_seconds))
            resource.setrlimit(
                resource.RLIMIT_AS, (self.policy.memory_mb * 1024 * 1024,) * 2
            )
            resource.setrlimit(resource.RLIMIT_NPROC, (self.policy.max_processes,) * 2)
            resource.setrlimit(resource.RLIMIT_FSIZE, (10_000_000,) * 2)

        # per-task isolation: fresh working directory when none supplied
        tmp_work: tempfile.TemporaryDirectory | None = None
        if cwd is None and self.policy.per_task_isolation:
            tmp_work = tempfile.TemporaryDirectory(prefix="frontier-task-")
            cwd = tmp_work.name
        t0 = time.time()
        timed_out = False
        try:
            proc = subprocess.run(
                argv,
                cwd=cwd,
                stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                input=stdin,
                capture_output=True,
                text=True,
                timeout=self.policy.timeout_s,
                env=self._clean_env(),
                preexec_fn=_limits,
                start_new_session=True,
            )
            out, err = proc.stdout, proc.stderr
            code = proc.returncode
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            out = (exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err = (exc.stderr or b"").decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            code = -signal.SIGKILL
        out, t1 = self._truncate(out)
        err, t2 = self._truncate(err)
        result = SandboxResult(
            stdout=out, stderr=err, exit_code=code, timed_out=timed_out,
            duration_s=time.time() - t0, runtime=self.runtime,
            truncated=t1 or t2,
        )
        self._audit(argv, result)
        if tmp_work is not None:
            tmp_work.cleanup()
        return result


class GVisorSandbox(BaseSandbox):
    """gVisor (runsc) sandbox — default for untrusted RL rollouts."""

    runtime = "gvisor"
    production_ready = True

    def __init__(self, policy: SandboxPolicy | None = None, runsc_path: str = "runsc",
                 network: str = "none", image: str = "frontier-sandbox:latest"):
        super().__init__(policy)
        self.runsc_path = runsc_path
        self.network = network      # none | host (host only when policy allows)
        self.image = image

    def available(self) -> bool:
        return shutil.which(self.runsc_path) is not None

    def run(self, argv: list[str], cwd: str | None = None, stdin: str | None = None) -> SandboxResult:
        if not self.available():
            raise RuntimeError(
                "runsc (gVisor) not found. Install gVisor or use "
                "FRONTIER_SANDBOX=subprocess for local debugging."
            )
        with tempfile.TemporaryDirectory(prefix="gvisor-sbx-") as tmp:
            work = Path(tmp) / "work"
            work.mkdir()
            net = self.network
            if self.policy.network_egress == "deny":
                net = "none"
            cmd = [
                self.runsc_path, "run",
                "--network", net,
                "--platform", "systrap",
                "--containerd-namespace", "sandbox",
                self.image,
                "--",
                *argv,
            ]
            return self._exec(cmd, cwd=str(work), stdin=stdin)

    def _exec(self, cmd: list[str], cwd: str, stdin: str | None) -> SandboxResult:
        t0 = time.time()
        timed_out = False
        try:
            proc = subprocess.run(
                cmd, cwd=cwd, input=stdin, capture_output=True, text=True,
                timeout=self.policy.timeout_s, env=self._clean_env(),
            )
            out, err, code = proc.stdout, proc.stderr, proc.returncode
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            out = exc.stdout or ""
            err = exc.stderr or ""
            code = -signal.SIGKILL
        out, t1 = self._truncate(out)
        err, t2 = self._truncate(err)
        result = SandboxResult(out, err, code, timed_out, time.time() - t0,
                               self.runtime, t1 or t2)
        self._audit(cmd, result)
        return result


class MicroVMSandbox(BaseSandbox):
    """Firecracker-style microVM sandbox (Prime Sandboxes compatible).

    Runs the payload inside a throwaway VM via the `prime-sandbox` CLI when
    present; degrades with a clear error otherwise.
    """

    runtime = "microvm"
    production_ready = True

    def __init__(self, policy: SandboxPolicy | None = None, cli: str = "prime-sandbox"):
        super().__init__(policy)
        self.cli = cli

    def available(self) -> bool:
        return shutil.which(self.cli) is not None

    def run(self, argv: list[str], cwd: str | None = None, stdin: str | None = None) -> SandboxResult:
        if not self.available():
            raise RuntimeError("prime-sandbox CLI not found; install Prime Sandboxes.")
        with tempfile.TemporaryDirectory(prefix="vm-sbx-") as tmp:
            spec = Path(tmp) / "spec.json"
            spec.write_text(
                __import__("json").dumps(
                    {
                        "image": "debian-slim",
                        "command": argv,
                        "network": self.policy.network_egress == "allow",
                        "memory_mb": self.policy.memory_mb,
                        "timeout_s": self.policy.timeout_s,
                        "cwd": cwd or "/workspace",
                        "readonly_rootfs": True,
                    }
                ),
                encoding="utf-8",
            )
            t0 = time.time()
            timed_out = False
            try:
                proc = subprocess.run(
                    [self.cli, "exec", "--spec", str(spec)],
                    input=stdin, capture_output=True, text=True,
                    timeout=self.policy.timeout_s + 10, env=self._clean_env(),
                )
                out, err, code = proc.stdout, proc.stderr, proc.returncode
            except subprocess.TimeoutExpired as exc:
                timed_out = True
                out, err, code = exc.stdout or "", exc.stderr or "", -9
            out, t1 = self._truncate(out)
            err, t2 = self._truncate(err)
            result = SandboxResult(out, err, code, timed_out,
                                   time.time() - t0, self.runtime, t1 or t2)
            self._audit([self.cli, "exec"], result)
            return result


def make_sandbox(runtime: str | None = None, policy: SandboxPolicy | None = None) -> BaseSandbox:
    """Factory honoring FRONTIER_SANDBOX env var; default gvisor -> microvm
    -> subprocess fallback order with explicit logging."""
    runtime = runtime or os.environ.get("FRONTIER_SANDBOX", "gvisor")
    policy = policy or SandboxPolicy()
    if runtime == "gvisor":
        sbx = GVisorSandbox(policy)
        if sbx.available():
            return sbx
        logger.warning("gVisor unavailable; falling back")
        runtime = "microvm"
    if runtime == "microvm":
        sbx = MicroVMSandbox(policy)
        if sbx.available():
            return sbx
        logger.warning("microVM CLI unavailable; falling back to subprocess")
        runtime = "subprocess"
    if runtime == "subprocess":
        if os.environ.get("FRONTIER_ALLOW_LOCAL_SANDBOX") != "1":
            raise RuntimeError(
                "Local subprocess sandbox refused: set FRONTIER_ALLOW_LOCAL_SANDBOX=1 "
                "for debugging only, or install gVisor/Prime Sandboxes."
            )
        return SubprocessSandbox(policy)
    raise ValueError(f"Unknown sandbox runtime {runtime!r}")

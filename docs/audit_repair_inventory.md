# Repair Inventory — Phase 1 Audit

Audit date: 2026-12-08 · Branch: `arena/a2a49183-olaniyan-samuel-akorede` @ `996ab8a`
Method: full read of all 78 Python modules + live tensor execution of every
model path with PyTorch 2.15 (CPU), subprocess-safety grep, fail-open review
of gate/verification code.

## Critical defects found and REPAIRED in this upgrade

| # | File | Defect | Evidence | Fix |
|---|------|--------|----------|-----|
| R1 | `models/config.py` | `ModelConfig.from_dict` passed `num_attention_heads` into `MLAConfig.__init__` (unexpected kwarg) — every flat-YAML model build crashed | `TypeError: MLAConfig.__init__() got an unexpected keyword argument` | Pop into `num_heads` exactly once |
| R2 | `models/layers/mamba2.py` | Dead line `B_t = B_param * dt.unsqueeze(-1)` with wrong broadcast (T vs d_inner); `A_dt` broadcast `(1,D,N)*(B,T,D)` mismatched trailing dims — **Mamba-2 could never run** | `RuntimeError: size of tensor a (16) must match b (64) at dim 2` | Removed dead line; `A.unsqueeze(0).unsqueeze(0) * dt.unsqueeze(-1)` → `(B,T,D,N)` |
| R3 | `models/layers/hybrid.py` | Dense FFN (`Expert`) returns a tensor but `HybridLayer` unpacked `(out, aux)` — dense backbone forward crashed; MoE path worked (returns tuple) | `ValueError: too many values to unpack (expected 2)` | Type-dispatch on FFN result; dense gets zero aux |
| R4 | `models/layers/mla.py` | RoPE applied to the **full cached** key sequence with **new-only** query positions — KV-cache decode crashed (16 vs 8 at dim 2) | `RuntimeError` in `RotaryEmbedding.forward` | Rotate cached rope keys with `arange(total_len)` |

## Defects repaired in this upgrade (security / verification correctness)

| # | File | Defect | Fix |
|---|------|--------|-----|
| R5 | `post_training/rlvr/rewards.py` | `AgentContainerReward` interpolated untrusted completion text into a `bash -c` string (shell injection) | Safe argv execution: submission written to temp file, passed as an argument; no shell |
| R6 | `post_training/rlvr/sandbox.py` | Proxy env vars implied to be a network boundary; local fallback indistinguishable from production | Proxy vars removed as a "control"; local subprocess runtime explicitly labelled **NON-PRODUCTION**; audit log + per-task isolation added; gVisor/microVM remain the only production runtimes |
| R7 | `beyond_frontier/formal/lean_auditor.py` | When `lean` binary was absent, audits could return **PASS** from text heuristics alone | Status is now `PASS` / `FAIL` / **`UNVERIFIED`**; UNVERIFIED never satisfies a gate; report records Lean version + source SHA-256 |
| R8 | `evals/gatekeeper.py` | Fail-open: demo/oracle results accepted, missing evidence = pass, no checkpoint-hash binding, no manifest integrity | **Fail-closed rewrite**: demo mode rejected, missing mandatory evidence rejected, checkpoint hash must match, HMAC-signed manifest required |
| R9 | `serving/prm/scorer.py` | Heuristic fallback could be reported as learned PRM verification | Results carry `source` + `is_learned`; heuristic never labelled "learned"; gate reports expose it |
| R10 | `models/adapters.py` | Path A (pretrained) loaders looked like the default path | `models/registry.py` enforces **MODE A (independent, random-init) as the only default**; pretrained selection requires explicit `mode="baseline"`; independent mode **raises** if a pretrained checkpoint id is supplied |

## Known limitations (unchanged, documented — not defects)

- `models/layers/mamba2.py` uses a Python-loop scan: correct but O(T) slow; the SSD kernel is a cluster-stage integration (recorded in RUNBOOK).
- NeMo Curator / DataTrove backends require those packages installed (raise with install instructions otherwise).
- GPU-only launchers (Megatron/MaxText) are command builders; they execute on cluster nodes.
- NumPy GRPO (`post_training/rlvr/grpo.py`) retained as an explicitly-labelled **reference implementation**; the production engine is `grpo_torch.py`.

## Test-suite baseline before upgrade

`pytest tests/ -q` → 135 passed (CPU, no torch). All of these remain green
after the upgrade; new torch-based tests are additive.

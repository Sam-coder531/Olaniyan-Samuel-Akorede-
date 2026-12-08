"""Tests: gradient-parity gate, launchers, cluster helpers, DiLoCo/TOPLOC."""

import json

import pytest

from infra.verify_gradient_parity import (
    make_fixed_batch,
    run_checks,
    run_multi_node,
    run_single_node,
    TinyLM,
    grad_l2,
)


def test_parity_all_checks_pass():
    results = run_checks(tolerance=1e-5, world=4)
    failed = [r.name for r in results if not r.passed]
    assert not failed, f"parity checks failed: {failed}"


def test_token_level_loss_differs_from_seq_mean():
    batch = make_fixed_batch(variable_lengths=True)
    model = TinyLM()
    from infra.verify_gradient_parity import mean_over_batch_loss

    token_loss, _ = run_single_node(batch, model)
    seq_loss = mean_over_batch_loss(batch, model)
    # variable lengths guarantee the two aggregations differ
    assert abs(token_loss - seq_loss) > 1e-6


def test_multi_node_matches_single_node_exactly():
    batch = make_fixed_batch(seed=99, variable_lengths=True)
    model = TinyLM()
    loss_s, grads_s = run_single_node(batch, model)
    loss_m, grads_m = run_multi_node(batch, model, world=2)
    assert abs(loss_s - loss_m) < 1e-9
    for k in grads_s:
        assert abs(float(grads_s[k].max()) - float(grads_m[k].max())) < 1e-9
    assert abs(grad_l2(grads_s) - grad_l2(grads_m)) < 1e-9


def test_zero_offload_adam_sync_check():
    results = run_checks(tolerance=1e-5, world=2)
    offload = next(r for r in results if r.name == "zero2_cpu_offload_adam_sync")
    assert offload.passed


def test_megatron_launcher_builds(monkeypatch, tmp_path):
    from infra.launchers.megatron_launcher import build_megatron_args, build_plan

    import yaml

    tier = yaml.safe_load(open("configs/tier_3_frontier_nvl72.yaml"))
    args = build_megatron_args(tier)
    joined = " ".join(args)
    assert "--num-experts 256" in joined
    assert "--context-parallel-size 8" in joined
    assert "--multi-latent-attention" in joined
    assert "--mtp-num-layers 4" in joined
    assert "--tri-mode-diffusion" in joined
    assert "--latent-moe" in joined

    # parity gate must be invoked; mock subprocess to avoid recursion cost
    import infra.launchers.megatron_launcher as ml

    calls = {}

    def fake_call(cmd, **kw):
        calls["cmd"] = cmd
        return 0

    monkeypatch.setattr("subprocess.call", fake_call)
    plan = build_plan("configs/tier_3_frontier_nvl72.yaml", verify_parity=True)
    assert "verify_gradient_parity" in " ".join(calls["cmd"])
    assert plan.backend == "megatron_core"
    assert plan.argv[0] == "torchrun"


def test_parity_failure_blocks_launch(monkeypatch):
    import infra.launchers.megatron_launcher as ml

    monkeypatch.setattr("subprocess.call", lambda *a, **k: 1)
    with pytest.raises(SystemExit):
        ml.build_plan("configs/tier_2_mid_cluster.yaml", verify_parity=True)


def test_torchtitan_and_maxtext_build():
    from infra.launchers.maxtext_launcher import build_plan as maxtext_plan
    from infra.launchers.torchtitan_launcher import build_plan as tt_plan
    import subprocess

    orig = subprocess.call
    subprocess.call = lambda *a, **k: 0
    try:
        tt = tt_plan("configs/tier_2_mid_cluster.yaml")
        assert tt.backend == "torchtitan"
        assert "--fsdp2" in tt.argv or any("fsdp2" in a for a in tt.argv)
        mx = maxtext_plan("configs/tier_3_frontier_nvl72.yaml")
        assert mx.backend == "maxtext_tpu_v7"
        assert "MaxText.train" in " ".join(mx.argv)
    finally:
        subprocess.call = orig


def test_axolotl_config_render():
    from infra.launchers.finetune_launcher import render_axolotl_config
    import yaml

    tier = yaml.safe_load(open("configs/tier_1_single_node.yaml"))
    cfg = render_axolotl_config(tier)
    assert "adapter: lora" in cfg
    assert "lora_r: 32" in cfg
    assert "base_model:" in cfg


def test_prime_diloco_simulation():
    from infra.launchers.prime_launcher import run_local_simulation

    rep = run_local_simulation("configs/tier_2_mid_cluster.yaml", steps=5)
    assert rep["sites_submitted"] > 0
    assert rep["poisoned_rejected"] is True
    assert rep["accepted"] < rep["sites_submitted"]


def test_hostfile_generation(tmp_path):
    from infra.launchers.base import write_hostfile

    p = write_hostfile(["n1", "n2"], 8, tmp_path / "hostfile")
    lines = p.read_text().splitlines()
    assert lines == ["n1 slots=8", "n2 slots=8"]


def test_capacity_plan():
    from infra.cluster import plan_capacity
    import yaml

    tier = yaml.safe_load(open("configs/tier_1_single_node.yaml"))
    plan = plan_capacity(tier)
    assert plan["expected_nodes"] == 1
    assert "gradient_parity" in plan["commands"]

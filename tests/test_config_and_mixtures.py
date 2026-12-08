"""Tests: tier configs, blend normalization, FinePDFs cap, DCVLM mixture."""

from pathlib import Path

import pytest

from data_factory.config import BlendConfig, DatasetSpec, blend_from_yaml
from data_factory.mixtures import (
    DCVLM_BASELINE,
    AnnealSchedule,
    audit_blend,
    dcvlm_mixture,
    load_dcvlm,
    video_mixture,
    speech_audio_mixture,
    embodied_mixture,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("tier", [
    "configs/tier_1_single_node.yaml",
    "configs/tier_2_mid_cluster.yaml",
    "configs/tier_3_frontier_nvl72.yaml",
])
def test_tier_yaml_parses(tier):
    import yaml

    cfg = yaml.safe_load((ROOT / tier).read_text())
    assert cfg["tier"] in (1, 2, 3)
    assert "foundation" in cfg and "training" in cfg and "evaluation" in cfg


def test_blend_normalization_and_caps():
    blend = BlendConfig(
        name="t", stage="pretrain",
        datasets=(
            DatasetSpec("a", 1.0, 100, "p", max_fraction=0.25),
            DatasetSpec("b", 1.0, 100, "p"),
            DatasetSpec("c", 1.0, 100, "p"),
        ),
    ).normalized()
    weights = {d.name: d.weight for d in blend.datasets}
    assert abs(sum(weights.values()) - 1.0) < 1e-9
    assert weights["a"] <= 0.25 + 1e-9


def test_pretrain_blend_yaml_validates():
    from data_factory.pipeline import run_blend_validation

    rep = run_blend_validation(ROOT / "configs/data/pretraining_blend.yaml")
    assert rep["ok"], rep["violations"]
    assert rep["weights"]["finepdfs"] <= 0.25 + 1e-9


def test_anneal_blend_yaml_validates():
    from data_factory.pipeline import run_blend_validation

    rep = run_blend_validation(ROOT / "configs/data/annealing_cooldown.yaml")
    assert rep["ok"], rep["violations"]


def test_dcvlm_mixture_sums_to_one():
    m = load_dcvlm(ROOT / "configs/data/dcvlm_mixture.yaml")
    assert abs(sum(m.values()) - 1.0) < 1e-9
    assert m["multimodal_instruction"] == 0.70
    assert m["text_only"] == 0.15
    assert m["image_caption_pairs"] == 0.10
    assert m["interleaved_documents"] == 0.05
    # default recipe constant matches
    assert {k: v for k, v, _ in DCVLM_BASELINE} == m


def test_anneal_schedule_ramps():
    pre = blend_from_yaml(ROOT / "configs/data/pretraining_blend.yaml")
    anl = blend_from_yaml(ROOT / "configs/data/annealing_cooldown.yaml")
    sched = AnnealSchedule(pretrain_blend=pre, anneal_blend=anl, cooldown_fraction=0.1)
    early = sched.blend_at(0.5)
    late = sched.blend_at(0.999)
    assert early.stage == "pretrain"
    assert late.stage == "anneal"
    # math dataset weight should grow during cooldown
    def w(blend, name):
        return next((d.weight for d in blend.datasets if d.name == name), 0.0)
    assert w(late, "nemotron_cc_math_4") > w(early, "nemotron_cc_math_4")


def test_audit_flags_research_only_license():
    blend = BlendConfig(
        name="bad", stage="pretrain",
        datasets=(DatasetSpec("lvd", 1.0, 100, "p", license="research-only"),),
    )
    audit = audit_blend(blend)
    assert not audit.ok


def test_modality_mixtures():
    speech = speech_audio_mixture()
    assert speech["total_hours"] == 113_900
    video = video_mixture()
    assert video["datasets"]["lvd_2m"]["verified"] is False
    emb = embodied_mixture()
    assert "genesis" in emb["differentiable_physics"]
    assert "meta_vjepa2" in emb["world_model_hooks"]

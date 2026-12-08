"""Tests: PRM scoring, test-time controllers, engine abstraction."""

from serving.engine import MockEngine, launch_sglang, launch_vllm
from serving.prm.scorer import HeuristicPRM, PRMScorer, split_steps
from serving.tts.controller import TestTimeController


def test_split_steps():
    text = "Step 1: parse the input.\n\nStep 2: compute the sum.\n\nStep 3: done."
    steps = split_steps(text)
    assert len(steps) >= 2


def test_heuristic_prm_scores_steps():
    prm = HeuristicPRM()
    good = ("First, identify the variables and their constraints carefully.\n\n"
            "Next, apply the distributive property to expand the product.\n\n"
            "Therefore, the total equals 42, which we therefore conclude.")
    score = prm.score(good)
    assert len(score.steps) >= 2
    assert 0.0 < score.mean_p <= 1.0
    assert score.path_p <= score.mean_p + 1e-9


def test_prm_hedges_lower_confidence():
    prm = HePRM = HeuristicPRM()
    hedged = "Maybe I think this could be right, not sure though."
    solid = "The integral evaluates to exactly 4.0, therefore the answer is 4."
    assert prm.score(solid).mean_p > prm.score(hedged).mean_p


def test_prm_scorer_fallback_without_model():
    s = PRMScorer(model_id=None)
    result = s.score("Some reasoning with a number 12 and computation12+1=13.")
    assert result.steps
    probs = s.step_probs("step one: compute\nstep two: verify")
    assert all(0 < p < 1 for p in probs)


def test_omega_step_value_monotone_in_success():
    lo = PRMScorer.omega_step_value(10, 2)
    hi = PRMScorer.omega_step_value(10, 9)
    assert hi > lo


def test_best_of_n_controller():
    ctrl = TestTimeController(MockEngine(), cfg={"best_of_n": 4})
    res = ctrl.best_of_n("problem", n=4)
    assert res.strategy == "best_of_n"
    assert len(res.candidates) == 4
    assert res.best.score == max(c.score for c in res.candidates)


def test_beam_search_controller():
    ctrl = TestTimeController(MockEngine(), cfg={"beam_width": 3})
    res = ctrl.beam_search("problem", width=3, beam_steps=3)
    assert res.strategy == "beam"
    assert res.candidates
    assert res.stats["expansions"] > 0


def test_mcts_controller_with_pruning():
    ctrl = TestTimeController(MockEngine())
    res = ctrl.mcts("problem", simulations=8, branch_factor=3, max_depth=3)
    assert res.strategy == "mcts"
    assert res.candidates
    assert "branches_pruned" in res.stats


def test_budget_forcing_controller():
    ctrl = TestTimeController(MockEngine())
    res = ctrl.budget_forcing("problem", max_think=500, extend_tokens=100,
                              target_confidence=0.99, max_rounds=3)
    assert res.strategy == "budget_forcing"
    assert res.stats["rounds"] >= 1


def test_run_dispatches_by_config():
    ctrl = TestTimeController(MockEngine(), cfg={"strategy": "best_of_n",
                                                 "best_of_n": 3})
    res = ctrl.run("q")
    assert res.strategy == "best_of_n"


def test_mock_engine_deterministic_at_temp_zero():
    e = MockEngine(responses=["A"])
    outs = e.complete("p", temperature=0.0, n=3)
    assert all(o.text == "A" for o in outs)
    assert e.stats.requests == 1


def test_engine_launch_argvs():
    sg = launch_sglang("m", quantization="fp8", speculative={"enabled": True,
                                                             "draft_tokens": 5})
    assert "--quantization" in sg and "fp8" in sg
    assert "--speculative-algorithm" in sg
    vl = launch_vllm("m", quantization="fp8", speculative={"enabled": True,
                                                           "draft_tokens": 6})
    assert "--quantization" in vl
    assert "--speculative-config" in vl


def test_build_engine_mock_flag():
    from serving.engine import build_engine

    eng = build_engine({"engine": "vllm", "mock": True})
    assert isinstance(eng, MockEngine)

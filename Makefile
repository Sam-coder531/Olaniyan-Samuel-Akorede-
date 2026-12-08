# Frontier AI Stack — common tasks
# Use: make validate | make test | make data | make parity | make posttrain | make serve | make gate

PY ?= python3
TIER ?= configs/tier_1_single_node.yaml

.PHONY: validate test data parity posttrain serve gate lint clean

validate:
	bash scripts/validate_env.sh

test:
	$(PY) -m pytest tests/ -q

data:
	bash scripts/build_data.sh --backend local --format webdataset

parity:
	bash scripts/run_parity.sh --tier $(TIER)

posttrain:
	FRONTIER_ALLOW_LOCAL_SANDBOX=1 bash scripts/run_sft_rlver.sh --tier $(TIER)

serve:
	bash scripts/run_serving.sh --tier $(TIER) --mock

gate:
	bash scripts/run_gate.sh --tier $(TIER) --demo

lint:
	$(PY) -m ruff check data_factory models infra post_training serving beyond_frontier evals tests || true

clean:
	rm -rf .frontier_data .frontier_evals /tmp/diloco_sim
	find . -name __pycache__ -type d -prune -exec rm -rf {} +

"""CLI for the data factory.

Usage examples:
    frontier-data validate-blend configs/data/pretraining_blend.yaml
    frontier-data run --input data/raw/*.jsonl --backend local --format webdataset
    frontier-data decontam-report --benchmark-root /datasets/benchmarks
    frontier-data synthetic --config configs/data/synthetic_curriculum.yaml
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from data_factory.config import DataFactoryConfig
from data_factory.decontam import BENCHMARK_REGISTRY, Decontaminator
from data_factory.pipeline import CurationPipeline, run_blend_validation
from data_factory.synthetic import build_generator_from_config, export_jsonl


def _cmd_validate_blend(args: argparse.Namespace) -> int:
    report = run_blend_validation(args.blend)
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


def _cmd_run(args: argparse.Namespace) -> int:
    cfg = DataFactoryConfig.from_yaml(args.config) if args.config else DataFactoryConfig(
        workdir=Path("./.frontier_data"),
        shards_dir=Path(args.out or "./.frontier_data/shards"),
    )
    if args.out:
        from dataclasses import replace

        cfg = replace(cfg, shards_dir=Path(args.out))
    bench_names = args.benchmarks.split(",") if args.benchmarks else list(
        cfg.decontam_benchmarks
    )
    if args.benchmark_root and bench_names:
        decontam = Decontaminator(
            benchmark_root=args.benchmark_root,
            ngram=cfg.decontam_ngram,
            benchmarks=bench_names,
        )
    else:
        decontam = Decontaminator(ngram=cfg.decontam_ngram)
    pipe = CurationPipeline(cfg, backend_name=args.backend, decontam=decontam)
    inputs = [p for pat in args.input for p in sorted(Path().glob(pat))] or args.input
    report = pipe.run(inputs, shard_fmt=args.format, limit=args.limit)
    print(json.dumps(report, indent=2))
    gate = pipe.validate_release_gate(max_contamination=args.max_contamination)
    print(json.dumps({"release_gate": gate}, indent=2))
    return 0 if gate["ok"] else 2


def _cmd_decontam_report(args: argparse.Namespace) -> int:
    names = args.benchmarks.split(",") if args.benchmarks else None
    d = Decontaminator(
        benchmark_root=args.benchmark_root,
        ngram=args.ngram,
        benchmarks=names,
    )
    for text in args.scan or []:
        clean = d.scan(text)
        print(json.dumps({"clean": clean, "preview": text[:80]}))
    print(json.dumps(d.report(), indent=2))
    print(f"registered benchmarks: {len(BENCHMARK_REGISTRY)}")
    return 0


def _cmd_synthetic(args: argparse.Namespace) -> int:
    cfg = DataFactoryConfig.from_yaml(args.config)
    gen = build_generator_from_config(cfg.synthetic)
    if not gen.client.health():
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": f"inference server unreachable at {gen.client.base_url}",
                    "hint": "start vLLM/SGLang first: see scripts/run_serving.sh",
                }
            ),
            file=sys.stderr,
        )
        return 3
    topics = [t.strip() for t in Path(args.topics).read_text().splitlines() if t.strip()]
    records = gen.run_textbook_curriculum(topics)
    n = export_jsonl(records, args.out)
    print(json.dumps({"written": n, "report": gen.report()}, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="frontier-data", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    pv = sub.add_parser("validate-blend", help="audit a blend YAML")
    pv.add_argument("blend")
    pv.set_defaults(fn=_cmd_validate_blend)

    pr = sub.add_parser("run", help="run the full curation pipeline")
    pr.add_argument("--input", nargs="+", required=True, help="paths or glob patterns")
    pr.add_argument("--config", default=None, help="DataFactoryConfig YAML")
    pr.add_argument("--backend", default="local", choices=["local", "nemo", "datatrove"])
    pr.add_argument("--format", default="webdataset", choices=["webdataset", "megatron"])
    pr.add_argument("--out", default=None)
    pr.add_argument("--benchmark-root", default=None)
    pr.add_argument("--benchmarks", default=None, help="comma-separated registry names")
    pr.add_argument("--max-contamination", type=float, default=0.0)
    pr.add_argument("--limit", type=int, default=None)
    pr.set_defaults(fn=_cmd_run)

    pd = sub.add_parser("decontam-report", help="index benchmarks / scan texts")
    pd.add_argument("--benchmark-root", required=True)
    pd.add_argument("--benchmarks", default=None)
    pd.add_argument("--ngram", type=int, default=13)
    pd.add_argument("--scan", nargs="*", default=None)
    pd.set_defaults(fn=_cmd_decontam_report)

    ps = sub.add_parser("synthetic", help="generate synthetic curriculum data")
    ps.add_argument("--config", required=True)
    ps.add_argument("--topics", required=True, help="one topic per line")
    ps.add_argument("--out", required=True)
    ps.set_defaults(fn=_cmd_synthetic)
    return p


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())

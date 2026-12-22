"""Research commands kept separate from the annual filing interface."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

from financial_evidence_engine.analysis import METRICS
from financial_evidence_engine.analyst import Budget, load_model
from financial_evidence_engine.benchmark import DATASETS, SPLITS, load_cases
from financial_evidence_engine.composition import Composition, interpret, is_composed_question
from financial_evidence_engine.datasets import export_verified
from financial_evidence_engine.environment import FinancialEnvironment
from financial_evidence_engine.evaluation import compare_reports, evaluate, load_report
from financial_evidence_engine.evidence import AnalysisError, evidence_bytes, read_json
from financial_evidence_engine.execution import RC2_ENGINE, execute
from financial_evidence_engine.factors import formation_panel, screen
from financial_evidence_engine.optimization import METHODS
from financial_evidence_engine.planning import Plan
from financial_evidence_engine.portable import reproduce, rerun, restore_workspace, revalidate
from financial_evidence_engine.proof import analysis_export, replay_export
from financial_evidence_engine.rewards import Reward
from financial_evidence_engine.store import connect
from financial_evidence_engine.traces import canonical
from financial_evidence_engine.training import TrainConfig, ablate, train

DEFAULT_DB = Path("evidence/fee.duckdb")


def register(commands):
    plan = commands.add_parser("plan", help="Inspect a deterministic annual research question")
    plan.add_argument("question")
    plan.set_defaults(handler=lambda args: interpret(args.question).to_dict())
    restore = commands.add_parser("restore", help="Verify a ZIP and seed a new research workspace")
    restore.add_argument("artifact", type=Path)
    restore.add_argument("--workspace", type=Path, required=True)
    restore.add_argument("--sha256", help="Expected ZIP digest from a trusted channel")
    restore.set_defaults(handler=_restore)
    run = commands.add_parser("execute", help="Run a question and freeze its evidence")
    source = run.add_mutually_exclusive_group(required=True)
    source.add_argument("question", nargs="?")
    source.add_argument("--plan", type=Path, help="Structured single-metric Plan JSON")
    source.add_argument(
        "--graph", type=Path, help="Structured fee-composition-v1, v2 or v3 JSON request"
    )
    run.add_argument("--db", type=Path, default=DEFAULT_DB)
    run.add_argument("--as-of", required=True)
    run.add_argument("--observed-only", action="store_true")
    replay = commands.add_parser("reproduce", help="Reproduce only from a portable ZIP")
    current = commands.add_parser("revalidate", help="Compare a ZIP with a current evidence store")
    current.add_argument("--db", type=Path, default=DEFAULT_DB)
    fresh = commands.add_parser("rerun", help="New provider decision on the frozen inputs")
    for parser in (run, fresh):
        parser.add_argument("--provider", required=parser is fresh)
        parser.add_argument("--model")
        parser.add_argument("--deadline", type=float)
        parser.add_argument("--output", type=Path, required=True)
    for parser in (run, replay, current, fresh):
        if parser is not run:
            parser.add_argument("artifact", type=Path)
            parser.add_argument("--sha256", help="Expected ZIP digest from a trusted channel")
        if parser is not current:
            parser.add_argument("--full", action="store_true", help="Include trace and proof DAG")
        parser.set_defaults(handler=_execution)

    dashboard = commands.add_parser(
        "dashboard", help="Serve the local research workbench on loopback"
    )
    dashboard.add_argument("--port", type=int, default=8765)
    dashboard.add_argument("--db", type=Path, default=DEFAULT_DB)
    dashboard.add_argument("--root", type=Path, default=Path("evidence"))
    dashboard.add_argument(
        "--policy", type=Path, help="Enable one verified CPU policy checkpoint in Model settings"
    )
    dashboard.add_argument(
        "--transformer", type=Path, help="Load a local CPU causal model with the transformer extra"
    )
    dashboard.set_defaults(handler=_serve)
    proof = commands.add_parser(
        "export-analysis", help="Save reproducible claim graphs and input hashes"
    )
    proof.add_argument("tickers", nargs="+")
    proof.add_argument("--years", type=int, nargs="+", required=True)
    proof.add_argument("--metrics", nargs="+", default=list(METRICS))
    proof.add_argument("--as-of", required=True)
    proof.add_argument("--observed-only", action="store_true")
    proof.add_argument("--output", type=Path, required=True)
    replay = commands.add_parser(
        "verify-export", help="Rebuild a saved analysis from original evidence"
    )
    replay.add_argument("path", type=Path)
    for cmd in (proof, replay):
        cmd.add_argument("--db", type=Path, default=DEFAULT_DB)
        cmd.set_defaults(handler=_proof)
    factors = commands.add_parser(
        "factors", help="Rank an explicit cross section of annual factors"
    )
    factors.add_argument("tickers", nargs="+")
    factors.add_argument("--fiscal-year", type=int, required=True)
    factors.add_argument("--as-of", required=True)
    historical = commands.add_parser(
        "formations", help="Build a historical panel from a JSON schedule"
    )
    historical.add_argument("schedule", type=Path)
    for parser in (factors, historical):
        parser.add_argument("--db", type=Path, default=DEFAULT_DB)
        parser.add_argument("--observed-only", action="store_true")
        parser.add_argument("--weights", nargs="+", metavar="FACTOR=WEIGHT")
        parser.set_defaults(handler=_factors)
    export = commands.add_parser(
        "export-sft", help="Replay and partition verified plan trajectories"
    )
    export.add_argument("run", type=Path)
    export.add_argument("--output", type=Path, required=True)
    export.add_argument("--db", type=Path, default=DEFAULT_DB)
    export.add_argument(
        "--exclude-guarded",
        action="store_true",
        help="Skip unsupported decisions made by the host or missing decision attribution",
    )
    export.set_defaults(
        handler=lambda args: export_verified(
            args.db, args.run, args.output, exclude_guarded=args.exclude_guarded
        )
    )
    episode = commands.add_parser(
        "episode", help="Score one submitted JSON plan against a verified case"
    )
    episode.add_argument("--dataset", choices=DATASETS, default=DATASETS[0])
    episode.add_argument("--case", required=True)
    episode.add_argument("--action", required=True)
    episode.add_argument("--db", type=Path, default=DEFAULT_DB)
    episode.set_defaults(
        handler=lambda args: FinancialEnvironment(
            args.db, load_cases(args.dataset, ids=[args.case]), _reward(args)
        ).episode(args.case, args.action)
    )
    fit = commands.add_parser("train", help="Fit a small CPU financial policy")
    fit.add_argument("--method", choices=["sft", *METHODS], required=True)
    fit.add_argument("--clip-low", type=float, default=0.2)
    fit.add_argument("--clip-high", type=float)
    fit.add_argument("--soft-buffer", type=int, default=0)
    study = commands.add_parser("ablate", help="Run matched CPU group policy training variants")
    for parser in (fit, study):
        parser.add_argument("examples", type=Path)
        parser.add_argument("--output", type=Path, required=True)
        parser.add_argument("--initial", type=Path, required=parser is study)
        parser.add_argument("--db", type=Path, default=DEFAULT_DB)
        parser.add_argument("--steps", type=int, default=10)
        parser.add_argument("--seed", type=int, default=17)
        parser.add_argument("--group-size", type=int, default=12)
        parser.add_argument("--iterations", type=int, default=2)
        parser.add_argument("--max-resamples", type=int, default=6)
        parser.add_argument("--learning-rate", type=float, default=0.2)
        parser.add_argument("--beta", type=float, default=0)
        parser.set_defaults(handler=_train)
    bench = commands.add_parser("benchmark", help="Check evidence and evaluate a provider")
    bench.add_argument("--db", type=Path, default=DEFAULT_DB)
    bench.add_argument("--runs", type=Path, default=Path("evidence/experiments"))
    bench.add_argument("--provider", default="scripted")
    bench.add_argument("--model")
    bench.add_argument("--dataset", choices=DATASETS, default=DATASETS[0])
    bench.add_argument("--split", choices=SPLITS)
    bench.add_argument("--cases", nargs="+")
    bench.add_argument("--deadline", type=float, default=20)
    bench.add_argument("--max-retries", type=int, default=0)
    bench.add_argument("--max-tokens", type=int, default=8192)
    for parser in (bench, episode, fit, study):
        parser.add_argument("--call-cost", default="0")
        parser.add_argument("--abstain-reward", default="1")
    bench.set_defaults(handler=_benchmark)
    compare = commands.add_parser("compare-runs", help="Compare equivalent experiment reports")
    compare.add_argument("before", type=Path)
    compare.add_argument("after", type=Path)
    compare.set_defaults(
        handler=lambda args: compare_reports(load_report(args.before), load_report(args.after))
    )


def _restore(args):
    path = restore_workspace(args.artifact, args.workspace, expected_sha256=args.sha256)
    return {"database": str(path), "historical_reproduction": "pass"}


def _execution(args):
    if args.command == "revalidate":
        return revalidate(args.artifact, args.db, expected_sha256=args.sha256)
    if args.command == "reproduce":
        record = reproduce(args.artifact, expected_sha256=args.sha256)
    elif args.command == "execute" and (
        args.plan or args.graph or is_composed_question(args.question)
    ):
        if args.provider is not None or args.model is not None or args.deadline is not None:
            raise AnalysisError("A composed request cannot use model settings")
        graph = args.question
        if args.plan or args.graph:
            obj = read_json(evidence_bytes(args.plan or args.graph, 32 * 1024))
            graph = Plan.from_request(obj) if args.plan else Composition.parse(obj)
        record = execute(
            args.db, graph, as_of=args.as_of, observed_only=args.observed_only, output=args.output
        )
    else:
        if args.output.exists():
            raise AnalysisError("Choose a new execution output file")
        options = dict(
            model=load_model("scripted" if args.provider is None else args.provider, args.model),
            output=args.output,
            budget=Budget(deadline_seconds=45 if args.deadline is None else args.deadline),
        )
        if args.command == "rerun":
            record = rerun(args.artifact, expected_sha256=args.sha256, **options)
        else:
            record = execute(
                args.db,
                args.question,
                as_of=args.as_of,
                observed_only=args.observed_only,
                **options,
            )
    if args.full:
        return record
    trace = record["trajectory"]
    result = {
        k: record[k]
        for k in (
            "format",
            "engine",
            "request",
            "validated_plan",
            "attribution",
            "verification",
            "sha256",
        )
    }
    result.update(
        run_id=trace["run_id"], final=trace["final"], observations=len(record["observations"])
    )
    if args.command == "reproduce":
        result["historical_reproduction"] = "pass"
        if record["engine"] == RC2_ENGINE or (
            record["format"] == "fee-execution-v1" and "intent_policy" not in trace
        ):
            result["scope_check"] = "legacy_recorded_scope_only"
    else:
        result["archive_sha256"] = sha256(args.output.read_bytes()).hexdigest()
        if "rerun_of" in trace:
            result["rerun_of"] = trace["rerun_of"]
    return result


def _proof(args):
    with connect(args.db, read_only=True) as db:
        if args.command == "verify-export":
            return replay_export(db, args.path)
        packet = analysis_export(
            db,
            tickers=[t.upper() for t in args.tickers],
            years=args.years,
            metrics=[m.replace("-", "_") for m in args.metrics],
            as_of=args.as_of,
            observed_only=args.observed_only,
        )
    with args.output.open("xb") as out:
        out.write(canonical(packet) + b"\n")
    return {
        "claims": len(packet["claims"]),
        "missing": len(packet["missing"]),
        "sha256": packet["sha256"],
    }


def _reward(args):
    return Reward(call_cost=args.call_cost, abstain=args.abstain_reward)


def _benchmark(args):
    report = evaluate(
        args.db,
        args.runs,
        load_model(args.provider, args.model),
        dataset=args.dataset,
        split=args.split,
        ids=args.cases,
        budget=Budget(
            deadline_seconds=args.deadline, max_retries=args.max_retries, max_tokens=args.max_tokens
        ),
        reward=_reward(args),
    )
    return {
        **{key: report[key] for key in ("id", "provider", "kind", "split", "dataset", "summary")},
        "directory": str(args.runs / report["id"]),
        "failed_cases": [case["id"] for case in report["results"] if not case["verified"]],
    }


def _train(args):
    settings = dict(
        steps=args.steps,
        seed=args.seed,
        group_size=args.group_size,
        iterations=args.iterations,
        max_resamples=args.max_resamples,
        learning_rate=args.learning_rate,
        beta=args.beta,
    )
    if args.command == "ablate":
        reports = ablate(
            args.db, args.examples, args.output, args.initial, reward=_reward(args), **settings
        )
        return {
            method: {k: r[k] for k in ("before", "after", "changed")}
            for method, r in reports.items()
        }
    config = TrainConfig(
        args.method,
        clip_low=args.clip_low,
        clip_high=args.clip_high,
        soft_buffer=args.soft_buffer,
        **settings,
    )
    report = train(args.db, args.examples, args.output, config, args.initial, _reward(args))
    return {
        k: report[k]
        for k in ("kind", "dataset", "examples", "config", "changed", "before", "after", "history")
    }


def _factors(args):
    weights = {}
    for item in args.weights or []:
        factor, _, value = item.partition("=")
        key = factor.replace("-", "_")
        if not value or key in weights:
            raise AnalysisError("Use unique factor=weight arguments")
        weights[key] = value
    options = {"weights": weights or None, "observed_only": args.observed_only}
    with connect(args.db, read_only=True) as db:
        if args.command == "factors":
            return screen(db, args.tickers, args.fiscal_year, args.as_of, **options)
        return formation_panel(db, read_json(args.schedule.read_bytes()), **options)


def _serve(args):
    from financial_evidence_engine.dashboard import serve

    return serve(args.db, args.root, args.port, policy=args.policy, transformer=args.transformer)

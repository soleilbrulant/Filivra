"""JSON-first command line interface to the research platform."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import duckdb

from financial_evidence_engine import __version__, research_cli
from financial_evidence_engine.analysis import METRICS, analyze
from financial_evidence_engine.analyst import Budget, ask, load_model, replay_trajectory
from financial_evidence_engine.composition import GraphError
from financial_evidence_engine.evidence import AnalysisError, EvidenceSession, write_json
from financial_evidence_engine.sec_client import SECClient, SECClientError
from financial_evidence_engine.store import (
    comparable,
    connect,
    derive,
    ingest,
    panel,
    query,
    validate_bundle,
    verify,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Filivra financial research on annual SEC filings")
    parser.add_argument("--version", action="version", version=f"fee {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    live = commands.add_parser("analyze", help="Retrieve SEC data and analyze one original 10-K")
    live.add_argument("ticker")
    live.add_argument("--fiscal-year", type=int, required=True)
    live.add_argument("--currency", default="USD")
    live.add_argument(
        "--as-of", help="Availability cutoff, with timezone; conservative daily policy; default now"
    )
    live.add_argument("--metrics", nargs="+", choices=[m.replace("_", "-") for m in METRICS])
    live.add_argument(
        "--evidence-dir", type=Path, help="New run directory; existing paths rejected"
    )
    replay = commands.add_parser(
        "replay", help="Recompute a saved query offline and verify its result"
    )
    replay.add_argument("directory", type=Path)
    persistent = commands.add_parser("ingest", help="Capture a ticker or ingest an existing bundle")
    persistent.add_argument("target", help="Ticker for live capture or existing bundle path")
    persistent.add_argument("--fiscal-year", type=int)
    persistent.add_argument("--as-of", help="Availability cutoff; default now")
    persistent.add_argument("--evidence-dir", type=Path)
    persistent.add_argument("--db", type=Path, default=Path("evidence/fee.duckdb"))
    lookup = commands.add_parser("query", help="Query persisted evidence offline")
    lookup.add_argument("ticker")
    lookup.add_argument("--fiscal-year", type=int, required=True)
    lookup.add_argument("--metric", required=True, choices=[m.replace("_", "-") for m in METRICS])
    lookup.add_argument("--as-of", required=True)
    lookup.add_argument("--accession")
    lookup.add_argument("--db", type=Path, default=Path("evidence/fee.duckdb"))
    comparison = commands.add_parser("compare", help="Compare company-specific fiscal years")
    comparison.add_argument("tickers", nargs="+")
    comparison.add_argument("--fiscal-year", type=int, required=True)
    comparison.add_argument(
        "--metric", default="net-profit-margin", choices=[m.replace("_", "-") for m in METRICS]
    )
    comparison.add_argument("--as-of", required=True)
    comparison.add_argument("--db", type=Path, default=Path("evidence/fee.duckdb"))
    verification = commands.add_parser("verify", help="Verify persisted financial evidence")
    verification.add_argument("ticker")
    verification.add_argument("--fiscal-year", type=int, required=True)
    verification.add_argument("--as-of", required=True)
    verification.add_argument("--db", type=Path, default=Path("evidence/fee.duckdb"))
    expand = commands.add_parser("derive", help="Select another fiscal year offline and ingest it")
    expand.add_argument("directory", type=Path)
    expand.add_argument("--fiscal-year", type=int, required=True)
    expand.add_argument("--as-of", required=True)
    expand.add_argument("--evidence-dir", type=Path)
    expand.add_argument("--db", type=Path, default=Path("evidence/fee.duckdb"))
    history = commands.add_parser("panel", help="Compare fiscal years, companies and metrics")
    history.add_argument("tickers", nargs="+")
    history.add_argument("--years", type=int, nargs="+", required=True)
    history.add_argument("--metrics", nargs="+", choices=[m.replace("_", "-") for m in METRICS])
    history.add_argument("--as-of", required=True)
    history.add_argument("--allow-missing", action="store_true")
    history.add_argument("--db", type=Path, default=Path("evidence/fee.duckdb"))
    for command in (history, comparison, lookup, verification):
        command.add_argument(
            "--observed-only",
            action="store_true",
            help="Require all source retrievals by the cutoff as well",
        )
    analyst = commands.add_parser("ask", help="Ask the bounded financial analyst")
    analyst.add_argument("question")
    analyst.add_argument("--observed-only", action="store_true")
    analyst.add_argument("--as-of", default=datetime.now(UTC).isoformat())
    analyst.add_argument(
        "--provider",
        default="scripted",
        help="scripted, apple, ollama, local, remote, policy, transformer, abstain, module:factory",
    )
    analyst.add_argument("--db", type=Path, default=Path("evidence/fee.duckdb"))
    analyst.add_argument("--trajectory", type=Path, default=Path("evidence/trajectories.jsonl"))
    analyst.add_argument("--model", help="HTTP model ID, CPU policy file or transformer directory")
    analyst.add_argument("--max-retries", type=int, default=0)
    analyst.add_argument("--max-tokens", type=int, default=8192)
    analyst.add_argument("--max-turns", type=int, default=4)
    analyst.add_argument("--max-tools", type=int, default=5)
    analyst.add_argument("--deadline", type=float, default=20.0)
    trajectory = commands.add_parser("replay-trajectory", help="Replay recorded tool executions")
    trajectory.add_argument("path", type=Path)
    trajectory.add_argument("--db", type=Path, default=Path("evidence/fee.duckdb"))
    research_cli.register(commands)
    args = parser.parse_args(argv)
    try:
        if hasattr(args, "handler"):
            result = args.handler(args)
        elif args.command == "ask":
            result = ask(
                args.question,
                args.db,
                as_of=args.as_of,
                model=load_model(args.provider, args.model),
                budget=Budget(
                    args.max_turns, args.max_tools, args.deadline, args.max_retries, args.max_tokens
                ),
                trajectory_path=args.trajectory,
                observed_only=args.observed_only,
            )
        elif args.command == "replay-trajectory":
            result = replay_trajectory(args.path, args.db)
        elif args.command in {"ingest", "derive", "query", "compare", "panel", "verify"}:
            writable = args.command in {"ingest", "derive"}
            with connect(args.db, read_only=not writable) as db:
                if args.command == "ingest":
                    candidate = Path(args.target)
                    if candidate.is_dir():
                        if args.fiscal_year is not None:
                            raise AnalysisError(
                                "Omit --fiscal-year when ingesting an existing bundle"
                            )
                        result = ingest(db, candidate)
                    else:
                        if args.fiscal_year is None:
                            raise AnalysisError("Live ticker ingestion requires --fiscal-year")
                        user_agent = os.environ.get("SEC_USER_AGENT", "").strip()
                        if not user_agent:
                            raise AnalysisError(
                                "Set SEC_USER_AGENT to a real project/contact identity"
                            )
                        directory = args.evidence_dir or Path("evidence/runs") / uuid4().hex
                        with SECClient(user_agent=user_agent) as client:
                            session = EvidenceSession(directory, client)
                            live_result = analyze(
                                session,
                                ticker=args.target,
                                fiscal_year=args.fiscal_year,
                                as_of=args.as_of or datetime.now(UTC).isoformat(),
                            )
                            write_json(directory / "result.json", live_result)
                        result = ingest(db, directory)
                        result["evidence_dir"] = str(directory)
                elif args.command == "derive":
                    target = args.evidence_dir or Path("evidence/runs") / uuid4().hex
                    derived = derive(args.directory, target, args.fiscal_year, args.as_of)
                    result = {
                        **ingest(db, target),
                        "evidence_dir": str(target),
                        "period": derived["period"],
                        "filing": derived["filing"],
                    }
                elif args.command == "panel":
                    result = panel(
                        db,
                        args.tickers,
                        args.years,
                        [m.replace("-", "_") for m in args.metrics or METRICS],
                        args.as_of,
                        observed_only=args.observed_only,
                        allow_missing=args.allow_missing,
                    )
                elif args.command == "query":
                    result = query(
                        db,
                        args.ticker,
                        args.fiscal_year,
                        args.metric.replace("-", "_"),
                        args.as_of,
                        args.accession,
                        observed_only=args.observed_only,
                    )
                elif args.command == "compare":
                    if not 2 <= len(args.tickers) <= 20 or len(
                        {ticker.upper() for ticker in args.tickers}
                    ) != len(args.tickers):
                        raise AnalysisError("Compare requires 2-20 distinct companies")
                    result = {
                        "fiscal_year_label": args.fiscal_year,
                        "metric": args.metric,
                        "companies": comparable(
                            [
                                query(
                                    db,
                                    ticker,
                                    args.fiscal_year,
                                    args.metric.replace("-", "_"),
                                    args.as_of,
                                    observed_only=args.observed_only,
                                )
                                for ticker in args.tickers
                            ]
                        ),
                    }
                else:
                    result = verify(
                        db,
                        args.ticker,
                        args.fiscal_year,
                        args.as_of,
                        observed_only=args.observed_only,
                    )
        elif args.command == "replay":
            _, result, _ = validate_bundle(args.directory)
            print(f"Offline replay verified: {args.directory}", file=sys.stderr)
        else:
            user_agent = os.environ.get("SEC_USER_AGENT", "").strip()
            if not user_agent:
                raise AnalysisError(
                    "Set SEC_USER_AGENT to your project/name and real contact email"
                )
            directory = args.evidence_dir or Path("evidence/runs") / uuid4().hex
            with SECClient(user_agent=user_agent) as client:
                session = EvidenceSession(directory, client)
                result = analyze(
                    session,
                    ticker=args.ticker,
                    fiscal_year=args.fiscal_year,
                    currency=args.currency,
                    as_of=args.as_of or datetime.now(UTC).isoformat(),
                    metrics=[m.replace("-", "_") for m in args.metrics] if args.metrics else None,
                )
                write_json(directory / "result.json", result)
            print(f"Evidence saved: {directory}", file=sys.stderr)
        print(json.dumps(result, indent=2, sort_keys=True))
        if (
            args.command in ("execute", "rerun")
            and (result.get("trajectory") or result)["final"]["status"] == "failure"
        ):
            return 1
        if args.command == "execute" and result["verification"].get("output") == "withheld":
            return 1
        if args.command == "revalidate" and result["status"] not in {
            "unchanged",
            "evidence_changed",
            "changed",
        }:
            return 1
        if args.command == "ask" and result["status"] != "success":
            return 1
        if args.command == "verify" and any(
            item["status"] != "pass" for item in result["checks"].values()
        ):
            return 1
        return 0
    except (AnalysisError, SECClientError, OSError, duckdb.Error) as exc:
        error = {"error": {"type": type(exc).__name__, "message": str(exc)}}
        if isinstance(exc, GraphError):
            error["error"]["code"] = exc.code
        if isinstance(exc, SECClientError):
            error["error"].update(url=exc.url, status_code=exc.status_code, attempt=exc.attempt)
        print(json.dumps(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

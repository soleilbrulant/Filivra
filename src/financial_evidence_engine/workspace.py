"""Local workbench services. All file locations and providers are server-owned."""

from __future__ import annotations

import os
import re
import tempfile
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from threading import Lock
from uuid import uuid4

from financial_evidence_engine.analysis import METRICS, TICKERS_URL, analyze
from financial_evidence_engine.analyst import Budget, interactive_run, load_model
from financial_evidence_engine.benchmark import DATASETS, SPLITS, load_cases
from financial_evidence_engine.composition import (
    Composition,
    interpret,
    is_composed_question,
    report,
)
from financial_evidence_engine.coverage import (
    Selection,
    SourceCache,
    available_metrics,
    candidate_years,
    issuer,
    search_directory,
)
from financial_evidence_engine.evaluation import compare_reports, evaluate, load_report
from financial_evidence_engine.evidence import (
    AnalysisError,
    EvidenceSession,
    Unavailable,
    read_json,
    timestamp,
    write_json,
)
from financial_evidence_engine.execution import execute, execution_record, pin_evidence
from financial_evidence_engine.factors import DEFAULT_WEIGHTS, FORMULAS, screen
from financial_evidence_engine.planning import TICKER, intent_issue
from financial_evidence_engine.portable import _pack, reproduce, rerun, revalidate
from financial_evidence_engine.proof import analysis_export, claim_graph
from financial_evidence_engine.providers import APPLE_BINARY, BUILT_INS, HTTPModel
from financial_evidence_engine.rewards import Reward
from financial_evidence_engine.sec_client import SECClient
from financial_evidence_engine.store import (
    annual,
    captured_at,
    check_annual_compatibility,
    connect,
    derive,
    ingest,
    panel,
    selection_checks,
    verify,
)
from financial_evidence_engine.traces import append_record, digest, read_records, replay_record

IDENTIFIER = re.compile("[a-f0-9]{32}")
ROUTES = {
    "catalog": (),
    "coverage": ("ticker", "cik", "as_of", "observed_only"),
    "ensure": ("ticker", "cik", "year", "as_of", "observed_only"),
    "search": ("query", "refresh"),
    "ingest": ("ticker", "year", "as_of", "mode"),
    "export": ("tickers", "years", "metrics", "as_of", "observed_only"),
    "panel": ("tickers", "years", "as_of", "observed_only"),
    "evidence": ("ticker", "year", "as_of", "observed_only", "metric"),
    "timeline": ("ticker", "years", "metric", "as_of", "show_events"),
    "factors": ("tickers", "year", "as_of", "observed_only", "weights"),
    "ask": ("question", "as_of", "observed_only", "provider", "model"),
    "plan": ("request",),
    "research": ("request", "as_of", "observed_only"),
    "runs": (),
    "benchmark": ("dataset", "split", "provider", "model", "call_cost"),
    "report": ("id",),
    "compare": ("before", "after"),
    "trajectory": ("id", "experiment", "replay"),
    "portable": ("id",),
}


def validate(route: str, body: dict):
    fields = set(ROUTES.get(route, ()))
    if isinstance(body, dict):
        if route == "ask" and "peers" in body:
            fields.add("peers")
        if route == "coverage" and "refresh" in body:
            fields.add("refresh")
        if route == "search" and "as_of" in body:
            fields.update(("as_of", "observed_only"))
    if route not in ROUTES or not isinstance(body, dict) or set(body) != fields:
        raise AnalysisError("Invalid request fields")
    for key, v in body.items():
        if key in ("refresh", "observed_only", "replay", "show_events"):
            if type(v) is not bool:
                raise AnalysisError("Expected a boolean option")
        elif key in ("year", "years"):
            years = v if key == "years" else [v]
            if (
                not isinstance(years, list)
                or not 1 <= len(years) <= 10
                or any(type(y) is not int or not 1900 <= y <= 9998 for y in years)
            ):
                raise AnalysisError("Invalid fiscal year selection")
        elif key in ("ticker", "tickers", "peers"):
            names = [v] if key == "ticker" else v
            if (
                not isinstance(names, list)
                or not 1 <= len(names) <= 20
                or any(not isinstance(t, str) or not TICKER.fullmatch(t) for t in names)
            ):
                raise AnalysisError("Invalid ticker selection")
        elif key == "cik":
            if not isinstance(v, str) or not re.fullmatch("[0-9]{10}", v) or not int(v):
                raise AnalysisError("Expected a ten-digit SEC CIK")
        elif key == "metrics":
            if not isinstance(v, list) or not v or any(m not in METRICS for m in v):
                raise AnalysisError("Invalid metric list")
        elif key == "request":
            if not (isinstance(v, dict) or (isinstance(v, str) and 1 <= len(v) <= 12_000)):
                raise AnalysisError("Expected a graph or a research question")
        elif key == "weights":
            if not isinstance(v, dict):
                raise AnalysisError("Expected factor weights")
        elif key == "experiment" and v == "":
            continue
        elif key in ("id", "before", "after", "experiment"):
            if not isinstance(v, str) or not IDENTIFIER.fullmatch(v):
                raise AnalysisError("Invalid run identifier")
        elif not isinstance(v, str) or len(v) > (2000 if key == "question" else 128):
            raise AnalysisError("Expected short text")
    if "as_of" in body:
        timestamp(body["as_of"])
    if "provider" in body and body["provider"] not in BUILT_INS:
        raise AnalysisError("Unknown dashboard provider")


class Workspace:
    def __init__(
        self,
        db: Path,
        root: Path,
        *,
        client: SECClient | None = None,
        policy: Path | None = None,
        transformer: Path | None = None,
    ):
        self.path = db
        self.root = root
        self.experiments = root / "experiments"
        self.questions = root / "questions"
        self.live = client
        self.policy = load_model("policy", str(policy)) if policy is not None else None
        self.transformer = (
            load_model("transformer", str(transformer)) if transformer is not None else None
        )
        self.lock = Lock()
        self.cache = SourceCache(root / "cache", self._client)
        self.directory = None
        # Only first use needs a writer. Existing panels can have other active readers.
        with connect(db, read_only=db.is_file()):
            pass

    def close(self):
        if self.live is not None:
            self.live.close()

    def _client(self):
        if self.live is None:
            identity = os.environ.get("SEC_USER_AGENT", "").strip()
            if not identity:
                raise AnalysisError("SEC retrieval requires SEC_USER_AGENT in the server process")
            self.live = SECClient(identity)
        return self.live

    def _read(self):
        return connect(self.path, read_only=True)

    def _providers(self):
        def public_id(provider):
            try:
                model = HTTPModel.configured(provider).model
                return "" if model == os.getenv("FEE_REMOTE_API_KEY") else model
            except AnalysisError:
                return ""

        local, ollama, remote = (public_id(p) for p in ("local", "ollama", "remote"))
        return {
            "scripted": {"label": "Scripted baseline", "enabled": True},
            "policy": {
                "label": "Trained CPU policy",
                "enabled": self.policy is not None,
                "model": self.policy.name if self.policy is not None else "",
            },
            "transformer": {
                "label": "Local transformer",
                "enabled": self.transformer is not None,
                "model": self.transformer.name if self.transformer is not None else "",
            },
            "apple": {"label": "Apple on device", "enabled": APPLE_BINARY.is_file()},
            "ollama": {"label": "Ollama", "enabled": True, "model": ollama, "editable": True},
            "local": {
                "label": "Local chat server",
                "enabled": True,
                "model": local,
                "editable": True,
            },
            "remote": {
                "label": "Remote HTTPS",
                "enabled": bool(remote),
                "model": remote,
            },
            "abstain": {"label": "Always abstain", "enabled": True},
        }

    def _model(self, provider, model):
        settings = self._providers()[provider]
        if not settings["enabled"]:
            raise AnalysisError("Provider is not configured on the server")
        if model and not settings.get("editable"):
            raise AnalysisError("Model selection is fixed by the server")
        if provider == "policy":
            return self.policy
        if provider == "transformer":
            return self.transformer
        return load_model(provider, model or None)

    def catalog(self):
        with self._read() as db:
            rows = db.execute("""
                SELECT DISTINCT t.ticker,t.cik,c.name,p.fiscal_year
                FROM ticker_observations t JOIN companies c USING(cik)
                JOIN reporting_periods p USING(bundle_id) JOIN filings f USING(bundle_id)
                ORDER BY t.ticker,p.fiscal_year""").fetchall()
            count = db.execute("SELECT count(*) FROM bundles").fetchone()[0]
        companies = {}
        for ticker, cik, name, year in rows:
            if ticker in companies and companies[ticker]["cik"] != cik:
                raise AnalysisError("Ambiguous company identity in catalog")
            company = companies.setdefault(
                ticker, {"ticker": ticker, "name": name, "cik": cik, "years": []}
            )
            company["years"].append(year)
        return {
            "companies": list(companies.values()),
            "bundles": count,
            "clock": datetime.now(UTC).isoformat(),
            "live": bool(self.live or os.environ.get("SEC_USER_AGENT", "").strip()),
            "providers": self._providers(),
            "metrics": list(METRICS),
            "factors": list(FORMULAS),
            "weights": DEFAULT_WEIGHTS,
            "datasets": {d: len(load_cases(d)) for d in DATASETS},
            "splits": list(SPLITS),
        }

    def _selection(self, as_of=None, observed_only=False, *, allow_live=True):
        # The newest eligible source wins. Resolve URLs internally and pin each
        # capture to its manifest before using the raw response.
        cutoff = timestamp(as_of) if observed_only else None
        sessions = {}

        def resolve(url):
            candidate = self.cache.lookup(url, cutoff)
            captured = timestamp(candidate.sources[0]["retrieved_at"]) if candidate else None
            with self._read() as db:
                rows = db.execute(
                    """SELECT b.id,b.path,e.retrieved_at,e.sha256
                FROM bundles b JOIN evidence_snapshots e ON b.id=e.bundle_id
                WHERE e.source_url=? ORDER BY b.id""",
                    [url],
                ).fetchall()
            eligible = [r for r in rows if not cutoff or timestamp(r[2]) <= cutoff]
            if eligible:
                key, path, when, sha = max(eligible, key=lambda r: timestamp(r[2]))
                if not captured or timestamp(when) > captured:
                    if key not in sessions:
                        sessions[key] = EvidenceSession(Path(path))
                    candidate = sessions[key]
                    _, source = candidate.fetch(url)
                    if (
                        candidate.bundle_id != key
                        or source["retrieved_at"] != when
                        or source["sha256"] != sha
                    ):
                        raise AnalysisError("Database snapshot disagrees with source")
            if candidate:
                return candidate
            if cutoff:
                raise Unavailable(
                    "No stored SEC snapshot by this cutoff. Later captures cannot fill this gap."
                )
            if not allow_live:
                raise Unavailable("Source absent from the offline cache")
            if not self.live and not os.environ.get("SEC_USER_AGENT", "").strip():
                raise Unavailable(
                    "No cached SEC response. Live access requires SEC_USER_AGENT on the server."
                )
            return self.cache.capture(url)

        return Selection(resolve)

    def search(self, query: str, refresh: bool, as_of=None, observed_only=False):
        if observed_only and refresh:
            raise AnalysisError("Snapshot-only searches cannot refresh the directory")
        try:
            if observed_only:
                directory, source = self._selection(as_of, True).fetch(TICKERS_URL)
            else:
                if refresh:
                    latest = self.cache.capture(TICKERS_URL, refresh=True)
                    self.directory = latest.fetch(TICKERS_URL)
                if self.directory is None:
                    self.directory = self._selection().fetch(TICKERS_URL)
                directory, source = self.directory
        except Unavailable as exc:
            return {"matches": [], "source": None, "reason": str(exc)}
        return {"matches": search_directory(directory, query), "source": source}

    def coverage(self, ticker, cik, as_of, observed_only, refresh=False):
        if refresh and observed_only:
            raise AnalysisError("Snapshot-only history cannot request a live refresh")
        try:
            session = self._selection(as_of, observed_only)
            if refresh:
                issuer(session, ticker, cik)
                # Refresh metadata first so a new 10-K can be resolved when its facts arrive.
                for path in ("submissions", "api/xbrl/companyfacts"):
                    self.cache.capture(f"https://data.sec.gov/{path}/CIK{cik}.json", refresh=True)
            return candidate_years(session, ticker, cik, as_of)
        except Unavailable as exc:
            return {"ticker": ticker, "cik": cik, "years": [], "reason": str(exc)}

    def _recover(self, db, selected, missing):
        """Try each eligible capture independently, checking agreement before any write."""
        originals = selected.observations
        anchor = next(iter(originals.values()))
        ticker, cik = anchor["company"]["ticker"], anchor["company"]["cik"]
        year, currency = anchor["query"]["fiscal_year"], anchor["query"]["currency"]
        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
        pending, proposals, seen = [], [], set()

        def consider(session):
            item, gaps = available_metrics(session, ticker, year, selected.as_of, currency=currency)
            proposals.append(item)
            if missing.keys() - gaps.keys():
                pending.append((session, item))
            for metric in list(missing):
                if metric in gaps:
                    missing[metric] = gaps[metric]
                else:
                    del missing[metric]

        # Even after the first successful recovery, check distinct captures for
        # conflicting, previously unmaterialized values. Never mix their operands.
        for key, original in originals.items():
            digest = original["facts"]["revenue"]["evidence"][0]["sha256"]
            if digest in seen:
                continue
            if len(seen) >= 32:
                raise AnalysisError("Too many distinct captures to validate one issuer-year")
            seen.add(digest)
            path = db.execute("SELECT path FROM bundles WHERE id=?", [key]).fetchone()[0]
            consider(Selection.replay(Path(path), key))

        # A refresh or a different fiscal year may already have supplied more
        # complete companyfacts. Never call a live provider to fill a cached gap.
        if missing:
            latest = self._selection(selected.as_of, selected.observed_only, allow_live=False)
            try:
                _, ref = latest.fetch(url)
                if ref["sha256"] not in seen:
                    issuer(latest, ticker, cik)
                    consider(latest)
            except Unavailable:
                pass  # No additional eligible local selection. Keep the explicit gaps.
        check_annual_compatibility([*originals.values(), *proposals])
        return pending

    def ensure(self, ticker, cik, year, as_of, observed_only):
        # dispatch serializes concurrent selections. The second request
        # rechecks the first one's evidence without making another SEC call.
        pending, recovered = [], []
        with self._read() as db:
            try:
                selected = annual(db, ticker, year, as_of, observed_only=observed_only)
            except Unavailable:
                selected = None
            if selected is not None:
                row = selected.metric("revenue")
                if row["cik"] != cik:
                    raise AnalysisError("Selected CIK conflicts with an existing filing")
                key = max(row["bundle_ids"], key=lambda k: len(selected.observations[k]["facts"]))
                item = selected.observations[key]
                missing = {}
                for metric in METRICS:
                    try:
                        selected.metric(metric)
                    except Unavailable as exc:
                        missing[metric] = str(exc)
                result = {"status": "cached", "bundle_id": key, "facts_added": 0}
                # A complete panel can still hide a disagreement in another narrow capture.
                if missing or len(selected.observations) > 1:
                    before = list(missing)
                    pending = self._recover(db, selected, missing)
                    recovered = [m for m in before if m not in missing]
        if selected is None:
            session = self._selection(as_of, observed_only)
            try:
                issuer(session, ticker, cik)
                item, missing = available_metrics(session, ticker, year, as_of)
            except Unavailable as exc:
                return {"status": "unavailable", "year": year, "reason": str(exc)}
            pending.append((session, item))
        if pending:
            added = 0
            with connect(self.path) as db:
                for session, item in pending:
                    target = self.root / "runs" / uuid4().hex
                    session.save(target, item)
                    result = ingest(db, target)
                    added += result["facts_added"]
            result["facts_added"] = added
            if recovered:
                result["recovered_metrics"] = recovered
        with self._read() as db:
            checked = verify(db, ticker, year, as_of, observed_only=observed_only)
        checks = checked["checks"]
        if checks["evidence_integrity"]["status"] != "pass":
            raise AnalysisError(checks["evidence_integrity"]["reason"])
        return {
            **result,
            "period": item["period"],
            "filing": item["filing"],
            "missing": missing,
            "checks": checks,
        }

    def ingest(self, ticker: str, year: int, as_of: str, mode: str):
        target = self.root / "runs" / uuid4().hex
        if mode == "capture":
            session = EvidenceSession(target, self._client())
            item = analyze(session, ticker=ticker, fiscal_year=year, as_of=as_of)
            write_json(target / "result.json", item)
        elif mode == "derive":
            with self._read() as db:
                row = db.execute(
                    """SELECT b.path,b.id FROM bundles b
                    JOIN ticker_observations t ON t.bundle_id=b.id
                    JOIN evidence_snapshots s ON s.bundle_id=b.id
                    WHERE t.ticker=? AND s.source_url LIKE '%/companyfacts/%'
                    ORDER BY s.retrieved_at DESC,b.id LIMIT 1""",
                    [ticker],
                ).fetchone()
            if not row:
                raise AnalysisError("No captured companyfacts for this ticker")
            if EvidenceSession(Path(row[0])).bundle_id != row[1]:
                raise AnalysisError("Capture manifest hash mismatch")
            item = derive(Path(row[0]), target, year, as_of)
            if item["company"]["ticker"] != ticker:
                raise AnalysisError("Source issuer mismatch")
        else:
            raise AnalysisError("Invalid ingestion mode")
        with connect(self.path) as db:
            result = ingest(db, target)
            annual(db, ticker, year, as_of)
        self.directory = None
        return {**result, "period": item["period"], "filing": item["filing"]}

    def panel(self, tickers, years, as_of, observed_only):
        with self._read() as db:
            table = panel(
                db,
                tickers,
                years,
                list(METRICS),
                as_of,
                allow_missing=True,
                observed_only=observed_only,
            )
            if len(tickers) == 1 and table["rows"]:
                end = max(row["fiscal_year"] for row in table["rows"])
                table["verification"] = verify(
                    db, tickers[0], end, as_of, observed_only=observed_only
                )
            if len(tickers) > 1 and len(years) == 1:
                # Rank signed figures before sending them to the browser. Converting
                # to a double for the bar lengths must not change the ordering.
                table["rows"].sort(
                    key=lambda r: (
                        METRICS.index(r["metric"]),
                        Decimal(r["result"]["value"]).copy_negate(),
                    )
                )
            return table

    def timeline(self, ticker, years, metric, as_of, show_events):
        """Compare independent as-of selections. Future event dates require an explicit opt-in."""
        if metric not in METRICS:
            raise AnalysisError("Unsupported history metric")
        as_of = timestamp(as_of).isoformat()
        result = {"ticker": ticker, "metric": metric, "as_of": as_of}
        with self._read() as db:
            for name, observed in (("filing", False), ("observed", True)):
                result[name] = panel(
                    db, [ticker], years, [metric], as_of, observed_only=observed, allow_missing=True
                )
            if show_events:
                # This separate retrospective calendar is never used as an input to either panel.
                events = []
                now = datetime.now(UTC).isoformat()
                for year in years:
                    try:
                        archive = annual(db, ticker, year, now)
                    except Unavailable:
                        continue
                    boundary = archive.metric("revenue")["available_from"]
                    event = {"year": year, "available_from": boundary, "captured_at": None}
                    try:
                        first = archive.metric(metric)["bundle_ids"][0]
                    except Unavailable:
                        pass
                    else:
                        event["captured_at"] = captured_at(archive.observations[first]).isoformat()
                    events.append(event)
                result["events"] = events
        return result

    def export(self, tickers, years, metrics, as_of, observed_only):
        with self._read() as db:
            return analysis_export(
                db,
                tickers=tickers,
                years=years,
                metrics=metrics,
                as_of=as_of,
                observed_only=observed_only,
            )

    def evidence(self, ticker, year, as_of, observed_only, metric):
        with self._read() as db:
            selection = annual(db, ticker, year, as_of, observed_only=observed_only)
            row = selection.metric(metric)
            bundle_id = row["bundle_ids"][0]
            item = selection.observations[bundle_id]
            path = db.execute("SELECT path FROM bundles WHERE id=?", [bundle_id]).fetchone()[0]
        session = EvidenceSession(Path(path))
        if session.bundle_id != bundle_id:
            raise AnalysisError("Capture changed during inspection")
        raw = {}
        for name in row["facts"]:
            extracts = []
            for ref in item["facts"][name]["evidence"]:
                node, _ = session.fetch(ref["source_url"])
                for key in ref["json_pointer"].split("/")[1:]:
                    node = node[int(key)] if isinstance(node, list) else node[key]
                if isinstance(node["val"], Decimal) or abs(node["val"]) >= 2**53:
                    node = {**node, "val": str(node["val"])}
                extracts.append({"pointer": ref["json_pointer"], "row": node})
            raw[name] = extracts
        return {
            "graph": claim_graph(selection, row, selection_checks(selection)),
            "measurement": row,
            "raw": raw,
            "company": item["company"],
            "filing": item["filing"],
            "sources": item["sources"],
        }

    def factors(self, tickers, year, as_of, observed_only, weights):
        with self._read() as db:
            return screen(db, tickers, year, as_of, observed_only=observed_only, weights=weights)

    def ask(self, question, as_of, observed_only, provider, model, peers=None):
        result, trace = interactive_run(
            question,
            self.path,
            as_of=as_of,
            observed_only=observed_only,
            model=self._model(provider, model),
            peers=peers,
            budget=Budget(deadline_seconds=45),
        )
        with self._read() as db:
            trace = pin_evidence(db, trace)
        append_record(self.questions / f"{result['run_id']}.jsonl", trace)
        return trace

    @staticmethod
    def _research_request(request):
        if isinstance(request, str):
            if not request.lstrip().startswith("{"):
                # Graph routes must never fall through to an agent, even on invalid input.
                if not is_composed_question(request):
                    if issue := intent_issue(request):
                        raise AnalysisError(issue[1])
                    raise AnalysisError(
                        "Specify a research question ending in a currency or a graph"
                    )
                return request
            request = read_json(request.encode("utf-8"))
        if isinstance(request, dict) and set(request) == {
            "tickers",
            "years",
            "metrics",
            "currency",
            "trend",
        }:
            return report(**request)
        return Composition.parse(request)

    def plan(self, request):
        source = self._research_request(request)
        return (interpret(source) if isinstance(source, str) else source).to_dict()

    def research(self, request, as_of, observed_only):
        """Freeze the same validated request as the CLI, including the original question."""
        source = self._research_request(request)
        with tempfile.TemporaryDirectory(prefix="fee-research-") as directory:
            path = Path(directory) / "execution.zip"
            execute(self.path, source, as_of=as_of, observed_only=observed_only, output=path)
            return path.read_bytes()

    def portable(self, id):
        trace = self.trajectory(id, "", False)["record"]
        if "evidence_set_sha256" not in trace:
            raise AnalysisError("This question predates portable capture. Run it again.")
        with self._read() as db:
            return _pack(db, execution_record(db, trace))

    def transfer(self, operation, archive, provider="", model=""):
        """Never read a provider, path or service configuration from an upload."""
        with self.lock:
            if operation == "reproduce":
                return reproduce(archive)
            if operation == "revalidate":
                return revalidate(archive, self.path)
            if operation != "rerun" or provider not in BUILT_INS:
                raise AnalysisError("Select a configured provider for a new run")
            with tempfile.TemporaryDirectory(prefix="fee-transfer-") as root:
                output = Path(root) / "new.zip"
                rerun(
                    archive,
                    model=self._model(provider, model),
                    output=output,
                    budget=Budget(deadline_seconds=45),
                )
                return output.read_bytes()

    def report(self, id):
        directory = self.experiments / id
        if directory.is_symlink() or (directory / "report.json").is_symlink():
            raise AnalysisError("Invalid experiment path")
        report = load_report(directory)
        if report["id"] != id:
            raise AnalysisError("Experiment ID mismatch")
        return report

    def runs(self):
        reports, questions, invalid = [], [], 0
        files = sorted(
            self.experiments.glob("*/report.json"), key=lambda p: p.stat().st_mtime, reverse=True
        )
        for path in files[:100]:
            if not IDENTIFIER.fullmatch(path.parent.name):
                continue
            try:
                report = self.report(path.parent.name)
                reports.append(
                    {
                        k: report[k]
                        for k in (
                            "id",
                            "dataset",
                            "split",
                            "provider",
                            "kind",
                            "summary",
                            "started_at",
                            "dataset_hash",
                            "source_ids",
                        )
                    }
                )
            except (AnalysisError, OSError, KeyError):
                invalid += 1
        traces = sorted(
            self.questions.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True
        )
        for path in traces[:30]:
            if not IDENTIFIER.fullmatch(path.stem):
                continue
            try:
                record = self.trajectory(path.stem, "", False)["record"]
                questions.append(
                    {k: record[k] for k in ("run_id", "question", "provider", "as_of")}
                )
            except (AnalysisError, OSError, KeyError):
                invalid += 1
        return {"reports": reports, "questions": questions, "invalid": invalid}

    def benchmark(self, dataset, split, provider, model, call_cost):
        return evaluate(
            self.path,
            self.experiments,
            self._model(provider, model),
            dataset=dataset,
            split=split or None,
            reward=Reward(call_cost=call_cost),
            budget=Budget(deadline_seconds=45),
        )

    def compare(self, before, after):
        return compare_reports(self.report(before), self.report(after))

    def trajectory(self, id, experiment, replay):
        path = self.questions / f"{id}.jsonl"
        expected = None
        if experiment:
            report = self.report(experiment)
            expected = next(
                (r["trace_sha256"] for r in report["results"] if r["run_id"] == id), None
            )
            if not expected:
                raise AnalysisError("Unknown experiment trajectory")
            path = self.experiments / experiment / "traces.jsonl"
        if path.is_symlink():
            raise AnalysisError("Invalid trajectory path")
        for record in read_records(path):
            if record.get("run_id") == id:
                if (
                    digest({k: v for k, v in record.items() if k != "sha256"})
                    != record.get("sha256")
                    or expected
                    and expected != record["sha256"]
                ):
                    raise AnalysisError("Trajectory digest mismatch")
                return {
                    "record": record,
                    "replay": replay_record(record, self.path) if replay else None,
                }
        raise AnalysisError("Unknown trajectory")

    def dispatch(self, route: str, body: dict):
        validate(route, body)
        # Serialize writes and reuse the single rate-limited SECClient for the server lifetime.
        with self.lock:
            return getattr(self, route)(**body)

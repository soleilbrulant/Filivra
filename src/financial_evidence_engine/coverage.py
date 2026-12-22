"""Discover original annual reports and reuse hashed SEC objects across selections."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from time import monotonic
from uuid import uuid4
from zoneinfo import ZoneInfo

from financial_evidence_engine.analysis import (
    METRICS,
    MissingInput,
    _annual,
    _cik,
    _date,
    _entries,
    _mapping,
    _resolve,
    analyze,
)
from financial_evidence_engine.evidence import (
    AnalysisError,
    EvidenceSession,
    Unavailable,
    evidence_bytes,
    read_json,
    timestamp,
    write_json,
)
from financial_evidence_engine.planning import TICKER
from financial_evidence_engine.sec_client import SECHTTPError


def search_directory(directory, query):
    term = query.strip().casefold()
    number = re.fullmatch(r"(?:cik[\s:#-]*)?([0-9]{1,10})", term)
    cik = number[1].zfill(10) if number else None
    words = re.findall(r"[a-z0-9]+", term)
    entries = []
    for entry in _mapping(directory, "SEC directory").values():
        if not isinstance(entry, dict):
            continue
        ticker, title = entry.get("ticker"), entry.get("title")
        if (
            not isinstance(ticker, str)
            or not TICKER.fullmatch(ticker)
            or not isinstance(title, str)
            or not title.strip()
        ):
            continue
        try:
            identifier = _cik(entry.get("cik_str"))
        except AnalysisError:
            continue
        name = title.casefold()
        symbol = ticker.casefold()
        if cik:
            if identifier != cik and symbol != term:
                continue
        elif (
            term
            and term not in symbol
            and term not in name
            and not (words and all(w in name for w in words))
        ):
            continue
        entries.append({"ticker": ticker, "name": title, "cik": identifier})
    entries.sort(
        key=lambda e: (
            e["ticker"].casefold() != term,
            e["name"].casefold() != term,
            not e["ticker"].casefold().startswith(term),
            not e["name"].casefold().startswith(term),
            e["ticker"],
        )
    )
    return entries[:20]


class SourceCache:
    """Each pointer selects one immutable, content-checked single-response capture."""

    def __init__(self, root, client):
        self.root = root
        self.client = client
        self.absent_until = {}

    def _path(self, url):
        return self.root / hashlib.sha256(url.encode()).hexdigest()

    def lookup(self, url, cutoff=None):
        directory = self._path(url)
        pointer = directory / "current.json"
        if not pointer.exists():
            return None
        name = read_json(evidence_bytes(pointer, 1024))
        if not isinstance(name, str) or not re.fullmatch("[a-f0-9]{64}", name):
            raise AnalysisError("Invalid SEC cache pointer")
        current = self._open(url, directory, name)
        if cutoff is None or timestamp(current.sources[0]["retrieved_at"]) <= cutoff:
            return current
        # A refresh must not erase access to a genuine earlier observation.
        prior = None
        for path in sorted(directory.iterdir()):
            if path.name == name or not re.fullmatch("[a-f0-9]{64}", path.name):
                continue
            candidate = self._open(url, directory, path.name)
            time = timestamp(candidate.sources[0]["retrieved_at"])
            if time <= cutoff and (
                prior is None or time > timestamp(prior.sources[0]["retrieved_at"])
            ):
                prior = candidate
        return prior

    @staticmethod
    def _open(url, directory, name):
        session = EvidenceSession(directory / name)
        if (
            session.bundle_id != name
            or len(session.sources) != 1
            or session.sources[0]["source_url"] != url
        ):
            raise AnalysisError("SEC cache manifest mismatch")
        return session

    def capture(self, url, *, refresh=False):
        if not refresh and self.absent_until.get(url, 0) > monotonic():
            raise Unavailable("SEC has no matching response for this issuer or filing")
        folder = self._path(url)
        staging = folder / uuid4().hex
        session = EvidenceSession(staging, self.client())
        try:
            session.fetch(url)
        except SECHTTPError as exc:
            if exc.status_code == 404:
                self.absent_until[url] = monotonic() + 300
                raise Unavailable("SEC has no matching response for this issuer or filing") from exc
            raise
        self.absent_until.pop(url, None)
        key = hashlib.sha256(evidence_bytes(staging / "manifest.json")).hexdigest()
        if not (folder / key).exists():
            staging.rename(folder / key)
        result = EvidenceSession(folder / key)
        if result.bundle_id != key:
            raise AnalysisError("SEC cache digest mismatch")
        write_json(folder / "current.json", key)
        return result


class Selection:
    """Collect only the sources actually read. Never reset a reused retrieval clock."""

    def __init__(self, resolve):
        self.resolve = resolve
        self.sources = []
        self.origins = {}
        self.query = {}

    @classmethod
    def replay(cls, path, bundle_id):
        """Pin the entire capture, including every original retrieval clock."""
        origin = EvidenceSession(path)
        if origin.bundle_id != bundle_id:
            raise AnalysisError("Capture manifest hash mismatch")
        session = cls(lambda _url: origin)
        session.sources = origin.sources
        session.origins = {ref["source_url"]: origin for ref in origin.sources}
        return session

    def set_query(self, query):
        self.query = query

    def fetch(self, url):
        if url not in self.origins:
            if len(self.origins) >= 64:
                raise AnalysisError("Too many historical submission pages")
            origin = self.resolve(url)
            _, ref = origin.fetch(url)
            self.origins[url] = origin
            self.sources.append(ref)
        return self.origins[url].fetch(url)

    def save(self, path: Path, result):
        path.mkdir(parents=True, exist_ok=False)
        (path / "raw").mkdir()
        for ref in self.sources:
            source = self.origins[ref["source_url"]].directory
            data = evidence_bytes(source / ref["raw_path"])
            if hashlib.sha256(data).hexdigest() != ref["sha256"]:
                raise AnalysisError("Source changed during selection")
            (path / ref["raw_path"]).write_bytes(data)
        write_json(
            path / "manifest.json",
            {"schema_version": 1, "query": self.query, "sources": self.sources},
        )
        write_json(path / "result.json", result)


def issuer(session, ticker, cik):
    company = _resolve(session, ticker)
    if company["cik"] != cik:
        raise AnalysisError("Ticker and CIK disagree with the SEC directory. Search again.")
    return company


def candidate_years(session, ticker, cik, as_of):
    """Only hints for the picker. analyze() must establish actual availability."""
    company = issuer(session, ticker, cik)
    data, source = session.fetch(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json")
    data = _mapping(data, "companyfacts")
    if _cik(data.get("cik")) != cik:
        raise AnalysisError("Companyfacts CIK mismatch")
    facts = _mapping(data.get("facts"), "facts").get("us-gaap")
    if not isinstance(facts, dict) or not facts:
        raise Unavailable(
            "No supported US-GAAP statements. IFRS and foreign annual forms are unsupported."
        )
    day = timestamp(as_of).astimezone(ZoneInfo("America/New_York")).date()
    years = {
        row["fy"]
        for row in _entries(facts, "revenue", "USD", source)
        if row.get("form") == "10-K"
        and row.get("fp") == "FY"
        and type(row.get("fy")) is int
        and 1900 <= row["fy"] <= 9998
        and _date(row.get("filed")) < day
        and _annual(row)
    }
    if not years:
        raise Unavailable(
            "No supported US-GAAP 10-K revenue in USD by this cutoff. Check issuer and date."
        )
    return {
        "ticker": ticker,
        "name": company["name"],
        "cik": cik,
        "years": sorted(years, reverse=True),
        "retrieved_at": source["retrieved_at"],
        "sha256": source["sha256"],
    }


def available_metrics(session, ticker, year, as_of, *, currency="USD"):
    """Narrow the canonical replay query only for genuinely unavailable inputs."""
    args = {"ticker": ticker, "fiscal_year": year, "as_of": as_of, "currency": currency}
    try:
        return analyze(session, **args), {}
    except MissingInput:
        pass
    # An original filing and a valid annual revenue anchor are mandatory.
    analyze(session, **args, metrics=["revenue"])
    missing = {}
    for metric in METRICS[1:]:
        try:
            analyze(session, **args, metrics=[metric])
        except MissingInput as exc:
            missing[metric] = str(exc)
    return analyze(session, **args, metrics=[m for m in METRICS if m not in missing]), missing

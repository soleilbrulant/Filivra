"""Small on-disk evidence bundles, not a database or a historical data cache."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from decimal import Decimal, DecimalException
from pathlib import Path
from typing import Any

from financial_evidence_engine.sec_client import DEFAULT_MAX_RESPONSE_BYTES, SECClient


class AnalysisError(Exception):
    """An explicit failure to establish a financially valid answer."""


class Unavailable(AnalysisError):
    """No eligible observations. Corrupt or conflicting evidence must not be treated as missing."""


def timestamp(value: str) -> datetime:
    """Require an explicit timezone; never assume a filing time is local time."""
    try:
        if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}"
            r"(?::[0-9]{2}(?:\.[0-9]{1,6})?)?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])?",
            value,
        ):
            raise ValueError
        result = datetime.fromisoformat(value)
        if result.tzinfo is None:
            raise AnalysisError(
                "Timestamp must include a timezone, for example 2024-11-02T00:00:00Z"
            )
        return result.astimezone(UTC)
    except (ValueError, OverflowError) as exc:
        raise AnalysisError("Invalid timestamp, expected date and time with timezone") from exc


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise AnalysisError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _invalid_constant(value: str) -> None:
    raise AnalysisError(f"Invalid JSON constant: {value}")


def read_json(content: bytes) -> Any:
    """Decode original bytes directly to decimals, avoiding binary float rounding."""
    try:
        return json.loads(
            content.decode("utf-8"),
            parse_float=Decimal,
            parse_constant=_invalid_constant,
            object_pairs_hook=_unique_keys,
        )
    except (ValueError, DecimalException, RecursionError) as exc:
        raise AnalysisError(f"Invalid evidence JSON: {exc}") from exc


def evidence_bytes(path: Path, limit: int = DEFAULT_MAX_RESPONSE_BYTES) -> bytes:
    if path.is_symlink() or not path.is_file() and path.exists():
        raise AnalysisError("Expected a regular evidence file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise AnalysisError("Evidence file exceeds size limit")
    return data


def write_json(path: Path, value: Any) -> None:
    """Atomic replacement inside a run directory; never publish a partial JSON file."""
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


class EvidenceSession:
    """Capture each SEC response once, or replay a bundle without a network client.

    The run directory must be new for live capture. Replay checks byte hashes;
    it does not authenticate a user-supplied manifest.
    """

    def __init__(self, directory: Path, client: SECClient | None = None) -> None:
        self.directory = directory
        self.client = client
        self.sources: list[dict] = []
        self.query: dict = {}
        self._payloads: dict[str, tuple[Any, dict]] = {}
        if client is not None:
            directory.mkdir(parents=True, exist_ok=False)
            (directory / "raw").mkdir()
            self._save_manifest()
        else:
            raw_manifest = evidence_bytes(directory / "manifest.json", 1024 * 1024)
            self.bundle_id = hashlib.sha256(raw_manifest).hexdigest()
            manifest = read_json(raw_manifest)
            if (
                not isinstance(manifest, dict)
                or set(manifest) != {"schema_version", "query", "sources"}
                or type(manifest["schema_version"]) is not int
                or manifest["schema_version"] != 1
            ):
                raise AnalysisError("Unsupported evidence manifest")
            self.query = manifest.get("query", {})
            self.sources = manifest.get("sources", [])
            if (
                not isinstance(self.query, dict)
                or not isinstance(self.sources, list)
                or len(self.sources) > 64
                or (directory / "raw").is_symlink()
            ):
                raise AnalysisError("Malformed evidence manifest")
            seen = set()
            for source in self.sources:
                if not isinstance(source, dict) or not isinstance(source.get("source_url"), str):
                    raise AnalysisError("Malformed evidence source")
                if source["source_url"] in seen:
                    raise AnalysisError("Duplicate source URL in evidence manifest")
                seen.add(source["source_url"])
                self._load(source)

    def _save_manifest(self) -> None:
        write_json(
            self.directory / "manifest.json",
            {
                "schema_version": 1,
                "query": self.query,
                "sources": self.sources,
            },
        )

    def set_query(self, query: dict) -> None:
        self.query = query
        if self.client is not None:
            self._save_manifest()

    def _load(self, source: dict) -> tuple[Any, dict]:
        digest = source.get("sha256", "")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise AnalysisError("Invalid evidence SHA-256")
        if set(source) != {"source_url", "sha256", "retrieved_at", "raw_path"} or (
            source["raw_path"] != f"raw/{digest}.json"
        ):
            raise AnalysisError("Invalid evidence source fields or raw path")
        if not re.fullmatch(
            r"https://(?:www\.sec\.gov/files/company_tickers|data\.sec\.gov/"
            r"(?:api/xbrl/companyfacts/CIK[0-9]{10}|submissions/CIK[0-9]{10}"
            r"(?:-submissions-[0-9]+)?))\.json",
            source["source_url"],
        ):
            raise AnalysisError("Unexpected SEC source URL")
        timestamp(source.get("retrieved_at"))
        path = self.directory / "raw" / f"{digest}.json"
        content = evidence_bytes(path)
        if hashlib.sha256(content).hexdigest() != digest:
            raise AnalysisError(f"Evidence hash mismatch: {path.name}")
        result = read_json(content), source
        self._payloads[source["source_url"]] = result
        return result

    def fetch(self, url: str) -> tuple[Any, dict]:
        if url in self._payloads:
            return self._payloads[url]
        if self.client is None:
            raise AnalysisError(f"Required source absent from offline bundle: {url}")
        response = self.client.get_json(url)
        digest = hashlib.sha256(response.content).hexdigest()
        if digest != response.sha256 or response.source_url != url:
            raise AnalysisError("Response provenance does not match request or bytes")
        path = self.directory / "raw" / f"{digest}.json"
        if path.exists() and path.read_bytes() != response.content:
            raise AnalysisError("Existing evidence object is corrupt")
        if not path.exists():
            path.write_bytes(response.content)
        source = {
            "source_url": response.source_url,
            "retrieved_at": response.retrieved_at.isoformat(),
            "sha256": digest,
            "raw_path": f"raw/{digest}.json",
        }
        self.sources.append(source)
        self._save_manifest()
        result = read_json(response.content), source
        self._payloads[url] = result
        return result

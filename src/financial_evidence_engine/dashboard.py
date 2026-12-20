"""A single-user, loopback-only HTTP surface for the research workspace."""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore

import duckdb

from financial_evidence_engine.composition import GraphError
from financial_evidence_engine.evidence import AnalysisError, read_json
from financial_evidence_engine.portable import MAX_ARCHIVE
from financial_evidence_engine.sec_client import SECClientError
from financial_evidence_engine.workspace import ROUTES, Workspace

STATIC = Path(__file__).with_name("static")
ASSETS = {
    "index.html": "text/html",
    "styles.css": "text/css",
    "app.js": "text/javascript",
    "ui.js": "text/javascript",
    "research.js": "text/javascript",
    "mark.svg": "image/svg+xml",
}
LIMIT = 16 * 1024
UPLOADS = {"/api/reproduce", "/api/revalidate", "/api/rerun"}
_TRANSFER = BoundedSemaphore(1)


class Handler(BaseHTTPRequestHandler):
    server_version = "Filivra"
    sys_version = ""

    def log_message(self, format, *args):
        # No URLs, prompts, IPs or provider errors in server access logs.
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def _send(self, status: int, body: bytes, kind: str):
        self.send_response(status)
        if kind == "application/zip":
            self.send_header("Content-Type", kind)
            self.send_header("Content-Disposition", 'attachment; filename="execution.zip"')
        else:
            self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; object-src 'none'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'none'; connect-src 'self'",
        )
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, data):
        self._send(
            status,
            json.dumps(data, allow_nan=False, default=str).encode("utf-8"),
            "application/json",
        )

    def _origin(self, post=False):
        port = self.server.server_port
        host = self.headers.get("Host")
        if self.headers.get_all("Host") != [host] or host not in (
            f"127.0.0.1:{port}",
            f"localhost:{port}",
        ):
            return False
        if post:
            return (
                self.headers.get_all("Origin") == [f"http://{host}"]
                and self.headers.get("X-FEE-Client") == "workbench"
                and len(self.headers.get_all("Content-Type", [])) == 1
                and self.headers.get_content_type()
                == ("application/zip" if self.path in UPLOADS else "application/json")
                and self.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin"
            )
        return True

    def do_GET(self):
        if not self._origin():
            return self._json(403, {"error": "Loopback host required"})
        name = "index.html" if self.path == "/" else self.path.removeprefix("/")
        if name not in ASSETS:
            return self._json(404, {"error": "Not found"})
        self._send(200, (STATIC / name).read_bytes(), ASSETS[name])

    def do_POST(self):
        if not self._origin(post=True):
            return self._json(403, {"error": "Same-origin workbench request required"})
        upload = self.path in UPLOADS
        if not upload and (not self.path.startswith("/api/") or self.path[5:] not in ROUTES):
            return self._json(404, {"error": "Unknown endpoint"})
        lengths = self.headers.get_all("Content-Length", [])
        if (
            len(lengths) != 1
            or not lengths[0].isascii()
            or not lengths[0].isdigit()
            or len(lengths[0]) > (8 if upload else 5)
            or not 1 <= int(lengths[0]) <= (MAX_ARCHIVE if upload else LIMIT)
            or "Transfer-Encoding" in self.headers
        ):
            return self._json(413, {"error": "Expected a bounded request body"})
        try:
            if upload:
                if not _TRANSFER.acquire(blocking=False):
                    return self._json(409, {"error": "An execution transfer is already active"})
                try:
                    length = int(lengths[0])
                    raw = self.rfile.read(length)
                    if len(raw) != length:
                        raise AnalysisError("Incomplete portable upload")
                    data = self.server.workspace.transfer(
                        self.path[5:],
                        raw,
                        self.headers.get("X-FEE-Provider", ""),
                        self.headers.get("X-FEE-Model", ""),
                    )
                finally:
                    _TRANSFER.release()
            else:
                request = read_json(self.rfile.read(int(lengths[0])))
                data = self.server.workspace.dispatch(self.path[5:], request)
            if isinstance(data, bytes):
                return self._send(200, data, "application/zip")
            self._json(200, data)
        except GraphError as exc:
            self._json(400, {"error": str(exc)[:300], "code": exc.code})
        except AnalysisError as exc:
            self._json(400, {"error": str(exc)[:300]})
        except SECClientError:
            self._json(502, {"error": "SEC retrieval failed. Check network and server identity."})
        except (OSError, duckdb.Error):
            self._json(
                409, {"error": "Database or evidence files unavailable. Check paths and locks."}
            )
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            self._json(400, {"error": "Invalid request or stored data"})


def serve(
    db: Path, root: Path, port: int, *, policy: Path | None = None, transformer: Path | None = None
) -> dict:
    if not 0 <= port <= 65535:
        raise AnalysisError("Invalid dashboard port")
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        server.workspace = Workspace(db, root, policy=policy, transformer=transformer)
        print(
            f"Filivra workbench  http://127.0.0.1:{server.server_port}", file=sys.stderr, flush=True
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.workspace.close()
    return {"status": "stopped"}

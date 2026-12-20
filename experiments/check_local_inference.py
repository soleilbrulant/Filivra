"""Exercise the local HTTP adapter on one public case using an actual CPU checkpoint.

The ephemeral loopback listener accepts only that case. Its compatible response
envelope wraps a real greedy completion. No credential or external service is used.
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

from financial_evidence_engine.benchmark import load_cases
from financial_evidence_engine.datasets import prompt
from financial_evidence_engine.evaluation import evaluate
from financial_evidence_engine.evidence import AnalysisError, read_json
from financial_evidence_engine.planning import INSTRUCTIONS, PLAN_SCHEMA
from financial_evidence_engine.providers import HTTPModel
from financial_evidence_engine.transformer import Transformer


def check(model_path: Path, db: Path, runs: Path, case_id: str) -> dict:
    case = load_cases(ids=[case_id])[0]
    adapter = Transformer(model_path, seed=17, max_length=48)
    endpoint = "/v1/chat/completions"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if (
                    self.path != endpoint
                    or self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}"
                    or any(
                        k in self.headers for k in ("Origin", "Authorization", "Transfer-Encoding")
                    )
                    or not 1 <= size <= 16384
                ):
                    raise ValueError
                request = read_json(self.rfile.read(size))
                question = request["messages"][1]["content"]
                if (
                    request["messages"]
                    != [
                        {"role": "system", "content": INSTRUCTIONS},
                        {"role": "user", "content": case.question},
                    ]
                    or request["model"] != adapter.name
                    or request["response_format"]["json_schema"]["schema"] != PLAN_SCHEMA
                    or request["stream"] is not False
                    or request["temperature"] != 0
                ):
                    raise ValueError
            except (AnalysisError, KeyError, ValueError, TypeError, IndexError):
                self.send_error(400)
                return
            inputs = adapter.encode(prompt(question))
            tokens = adapter.sample(inputs, greedy=True)
            content = adapter.decode(tokens)
            end = tokens[-1] == adapter.tokenizer.eos_token_id
            result = {
                "choices": [
                    {
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "stop" if end else "length",
                    }
                ],
                "usage": {"prompt_tokens": inputs.size(1), "completion_tokens": len(tokens)},
            }
            data = json.dumps(result).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        server.timeout = 20
        url = f"http://127.0.0.1:{server.server_port}{endpoint}"
        client = HTTPModel("local", adapter.name, url)
        thread = Thread(target=server.handle_request, daemon=True)
        thread.start()
        report = evaluate(db, runs, client, ids=[case.id])
        thread.join(timeout=2)
    return {"experiment": report["id"], **report["results"][0]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--db", type=Path, default=Path("evidence/research.duckdb"))
    parser.add_argument("--runs", type=Path, default=Path("evidence/experiments"))
    parser.add_argument("--case", default="a-margin")
    args = parser.parse_args()
    result = check(args.model, args.db, args.runs, args.case)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["verified"] else 1)

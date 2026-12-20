"""Single-decision financial reasoning environment with independent terminal checks."""

from __future__ import annotations

from pathlib import Path

from financial_evidence_engine.analyst import ModelResponse, run_agent
from financial_evidence_engine.benchmark import Case, prepare
from financial_evidence_engine.datasets import prompt
from financial_evidence_engine.evidence import AnalysisError, read_json
from financial_evidence_engine.planning import Plan
from financial_evidence_engine.rewards import Reward, score


class ActionModel:
    name = "submitted-plan"
    kind = "policy_action"

    def __init__(self, plan: Plan):
        self.plan = plan

    def respond(self, messages: list[dict], tools: dict) -> ModelResponse:
        result = self.plan.response(messages[0]["content"], messages[1]["content"])
        if result.operation == "abstain" and self.plan != Plan("abstain", "unsupported", (), ()):
            # Scope-guard refusals cannot earn the reward for deliberately abstaining.
            raise AnalysisError("Invalid policy action")
        return result


class FinancialEnvironment:
    def __init__(self, db_path: Path, cases: list[Case], reward: Reward | None = None):
        self.db_path = db_path
        self.reward = reward or Reward()
        self.truths = prepare(db_path, cases)
        self.current: str | None = None

    def reset(self, case_id: str) -> dict:
        if case_id not in self.truths:
            raise AnalysisError("Unknown financial episode")
        self.current = case_id
        case = self.truths[case_id].case
        return {"prompt": prompt(case.question), "as_of": case.as_of}

    def step(self, action: str | dict) -> dict:
        if self.current is None:
            raise AnalysisError("Reset before starting an episode")
        truth = self.truths[self.current]
        self.current = None
        try:
            if isinstance(action, str):
                if len(action) > 4096:
                    raise AnalysisError("Oversize action")
                action = read_json(action.encode())
            plan = Plan.parse(action)
        except (AnalysisError, ValueError, TypeError):
            return {
                "done": True,
                "reward": self.reward.invalid,
                "verified": False,
                "signals": {"valid_action": False},
                "termination": "invalid_action",
            }
        output, trace = run_agent(
            truth.case.question, self.db_path, as_of=truth.case.as_of, model=ActionModel(plan)
        )
        return {
            "done": True,
            "termination": output["termination_reason"],
            "answer": output.get("answer"),
            "trace": trace,
            **score(trace, truth, self.db_path, self.reward),
        }

    def episode(self, case_id: str, action: str | dict) -> dict:
        self.reset(case_id)
        return self.step(action)

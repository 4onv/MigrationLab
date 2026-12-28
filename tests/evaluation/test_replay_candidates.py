"""Replayed plans meet the same checks as in a live review."""

import sys
from pathlib import Path

from migproto import cli, runner_api

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "evaluation"))
import replay_candidates  # noqa: E402


def test_replay_adds_no_tester_cases(monkeypatch):
    commands = []

    class Popen:
        def __init__(self, cmd, **kw):
            commands.append(cmd)

        def communicate(self, timeout=None):
            return "", None
    monkeypatch.setattr(replay_candidates.subprocess, "Popen", Popen)
    replay_candidates.execute({"scenario": "rename-note", "plan": {"plan_id": "p"}}, 5, 1)

    seen = {}
    monkeypatch.setattr(cli, "_run", lambda name, go: go(None) and 0)

    class Report:
        def as_dict(self):
            return {"verdict": "pass"}
    monkeypatch.setattr(runner_api, "execute_plan",
                        lambda plan, **kw: seen.update(kw) or Report())
    argv = commands[0][3:]
    argv[argv.index("--plan") + 1] = str(
        Path(__file__).parents[2] / "research/scenarios/proposals/scripted/plan_v2.json")
    cli.main(argv)
    assert seen["extra_tests"] is None

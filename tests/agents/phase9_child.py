"""Run the real Phase 9 driver in its own process with every outside service replaced.

Used by test_phase9.py: python phase9_child.py RUNS REPLIES (record | offline ... | live ...).
`record` makes the saved Phase 5 review that the replay needs. The other modes are the driver's own
command line. Model replies come from REPLIES. The profile, dry run, runner, database, cache and
sockets are fakes, and any other connection fails.
"""

from functools import partial
import json
from pathlib import Path
import socket
import sys
from types import SimpleNamespace

import psycopg
import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "arc")]
import phase9  # noqa: E402

RUNS, REPLIES, KEY, PROMPT = Path(sys.argv[1]), Path(sys.argv[2]), "test-key", 3819
PROFILE = {"table": "account_user", "rows": 245, "columns": [], "constraints": [], "indexes": []}


def reply(body, status=200):
    def raise_for_status():
        if status >= 400:
            raise requests.HTTPError(str(status))
    return SimpleNamespace(status_code=status, text="", json=lambda: body,
                           raise_for_status=raise_for_status)


def server(url, **kwargs):
    assert kwargs["headers"] == {"Authorization": f"Bearer {KEY}"}
    if url.endswith("/models"):
        return reply({"data": [{"id": "qwen3.8-27b", "max_model_len": 131072}]})
    if url.endswith("/tokenize"):
        return reply({"count": PROMPT})
    assert url.endswith("/chat/completions")
    return reply(next(generations))


class Database:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def execute(self, sql, params):
        assert sql.startswith("SELECT ")
        return SimpleNamespace(fetchone=lambda: (1,))


class Cache(Database):
    def sendall(self, data):
        assert data == b"PING\r\n"

    def recv(self, _):
        return b"+PONG\r\n"


def connect(address, *_):
    if address[1] != 56379:
        raise ConnectionRefusedError   # a free app port
    return Cache()


def forbidden(*_args, **_kwargs):
    raise AssertionError("a real connection was attempted")


def staged_run(log, plan, tests, provenance, **kwargs):
    assert kwargs["strict"] is True and kwargs["rows"] == 100_000
    log.check("case.ok", True)
    return {"ok": True, "plan_id": plan["plan_id"], "halted": None, "stages": [], "failed_checks": []}


def dry_run(*_, reports=iter([["one problem"]])):   # the first plan needs one repair
    return {"flags": next(reports, []), "first_error": None, "probes": [], "stages": []}


def use_env(env, real=phase9.use_env):
    real(env)
    from migproto import cli, runner_api
    from migproto.runner import staged
    from migproto.agents.prompts import roles
    cli.RunLog = partial(cli.RunLog, root=RUNS)
    staged.run, runner_api.dry_run = staged_run, dry_run
    runner_api.scenario_profile = lambda *_: PROFILE
    roles.gather_hits = lambda *_, **__: []


def record():
    serving = dict(line.split("=", 1) for line in
                   (REPLIES.parent / "serving" / "serving.env").read_text().splitlines())
    phase9.use_env({**phase9.cell_env(1, serving, "http://127.0.0.1:9/v1"),
                    "MIGPROTO_LLM_API_KEY": KEY})
    from migproto import cli
    from migproto.agents import loop
    return cli._run("agent-loop-llm", lambda log: loop.run(log, "llm", topology="solo", request={
        "scenario": "merge-duplicates", "budget": phase9.BUDGET}))


generations = iter(json.loads(REPLIES.read_text()))
phase9.RUNS, phase9.use_env = RUNS, use_env
phase9.PINS.clear()   # the draft here is synthetic
requests.get = requests.post = server
psycopg.connect = lambda *_, **__: Database()
socket.create_connection, socket.socket.connect = connect, forbidden

if __name__ == "__main__":
    code = record() if sys.argv[3] == "record" else phase9.main(sys.argv[3:])
    assert next(generations, None) is None, "not every reply was used"
    sys.exit(code)

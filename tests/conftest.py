"""Test tiers and prerequisites. See docs/guides/tiers.md.

A test declares what it needs with a marker. A selected test whose prerequisite is missing stops the
session before any test runs. Nothing is skipped for a missing service, and any skip fails the run.
"""

from collections import Counter
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[1]
MARKERS = {
    "postgres": "needs the local Postgres server",
    "seed": "needs the seeded template database (implies postgres)",
    "saleor": "needs the Saleor worktrees and their environment",
    "tickets": "needs the tickets application's own environment",
    "local_artifacts(*paths)": "needs these files, which are not in git; paths from the repository root",
}
INTEGRATION_REQUIRES = ("postgres", "seed", "saleor", "tickets")
REPLAY = {"tests/memory/test_adapter.py", "tests/ui/test_ui.py",
          "tests/memory/test_replay_examples.py", "tests/ui/test_portable_replay.py"}
TIERS = {"unit": {"unit"}, "replay": {"replay"}, "cpu": {"unit", "replay"},
         "integration": {"integration"}, "local": {"local"},
         "all": {"unit", "replay", "integration", "local"}}
COUNTS = pytest.StashKey[Counter]()
PROBLEMS = pytest.StashKey[list]()
PASSED = pytest.StashKey[list]()


def needs(item) -> set[str]:
    found = {m.name for m in item.iter_markers()} & {*INTEGRATION_REQUIRES, "local_artifacts"}
    return found | {"postgres"} if "seed" in found else found


def tier(item) -> str:
    found = needs(item)
    if found:
        return "local" if "local_artifacts" in found else "integration"
    path = item.path
    return ("replay" if path.is_relative_to(ROOT) and path.relative_to(ROOT).as_posix() in REPLAY
            else "unit")


def missing(required, artifacts=()) -> list[str]:
    """One line for each missing prerequisite. Reads only: a query, or whether a path exists."""
    from migproto.apps.tickets import ticket_app
    from migproto.core import config
    from migproto.databases.postgresql import db
    from migproto.definitions import scenarios  # noqa: F401 - registers its worktrees

    out = []
    if {"postgres", "seed"} & set(required):
        where = f"{config.PG_HOST}:{config.PG_PORT}"
        try:
            with psycopg.connect(db.url("postgres"), autocommit=True, connect_timeout=3) as conn:
                seeded = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s",
                                      (config.SEED_DB,)).fetchone()
        except psycopg.Error as exc:
            reason = (str(exc).strip().splitlines() or [type(exc).__name__])[0]
            out.append(f"postgres: no usable server at {where} ({reason}); "
                       "run: uv run migproto setup")
            if "seed" in required:
                out.append("seed: could not be checked without postgres")
        else:
            if "seed" in required and not seeded:
                out.append(f"seed: database {config.SEED_DB} does not exist at {where}; "
                           "run: uv run migproto baseline")
    if "saleor" in required:
        paths = [config.VENV_PY, *(w / "manage.py" for w in config.WORKTREES.values())]
        out += [f"saleor: {p} does not exist; run: uv run migproto setup"
                for p in paths if not p.is_file()]
    if "tickets" in required and not ticket_app.VENV_PY.is_file():
        out.append(f"tickets: {ticket_app.VENV_PY} does not exist; run: uv venv --python 3.12 "
                   f'examples/apps/tickets/.venv && uv pip install --python "{ticket_app.VENV_PY}" '
                   "-r examples/apps/tickets/requirements.lock")
    return out + [f"local_artifacts: {p} does not exist; it is local and not in git"
                  for p in sorted(set(artifacts)) if not (ROOT / p).exists()]


def _stop(lines) -> None:
    raise pytest.UsageError("missing prerequisites, no test was run:\n  " + "\n  ".join(lines)
                            + "\nWithout services, run: pytest --tier cpu")


def pytest_addoption(parser):
    parser.addoption("--tier", choices=TIERS, default="all",
                     help="cpu = unit + replay, no services; integration = Postgres, seed, "
                          "Saleor and tickets; local = files that are not in git (default: all)")


def pytest_configure(config):
    for name, text in MARKERS.items():
        config.addinivalue_line("markers", f"{name}: {text}")
    config.stash[COUNTS], config.stash[PROBLEMS], config.stash[PASSED] = Counter(), [], []


def pytest_sessionstart(session):
    """The integration tier needs everything on its list, whatever else selects the tests."""
    option = session.config.option
    if option.tier == "integration" and not option.collectonly:
        if lines := missing(INTEGRATION_REQUIRES):
            _stop(lines)


@pytest.hookimpl(trylast=True)   # after -k and -m
def pytest_collection_modifyitems(config, items):
    known = {line.split(":")[0].split("(")[0].strip() for line in config.getini("markers")}
    if unknown := sorted({f"{m.name} ({i.nodeid})" for i in items for m in i.iter_markers()
                          if m.name not in known}):
        raise pytest.UsageError("unknown markers: " + ", ".join(unknown))
    config.stash[COUNTS].update(map(tier, items))
    wanted = TIERS[config.option.tier]
    if dropped := [i for i in items if tier(i) not in wanted]:
        config.hook.pytest_deselected(items=dropped)
        items[:] = [i for i in items if tier(i) in wanted]
    if config.option.collectonly:
        return
    required = set().union(*map(needs, items))
    artifacts = [p for i in items for m in i.iter_markers("local_artifacts") for p in m.args]
    if lines := missing(required, artifacts):
        _stop(lines)


@pytest.fixture(autouse=True)
def _declared_postgres_only(request, monkeypatch):
    """A test that does not declare Postgres fails if it connects, even where a server is running."""
    if "postgres" not in needs(request.node):
        monkeypatch.setattr(psycopg, "connect", lambda *a, **k: pytest.fail(
            "this test connects to Postgres; mark it postgres or seed"))


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item):
    report = yield
    if report.skipped or hasattr(report, "wasxfail"):
        item.config.stash[PROBLEMS].append(f"unexpected skip or xfail: {item.nodeid} "
                                           f"({getattr(report, 'wasxfail', report.longrepr)})")
    elif report.when == "call" and report.passed:
        item.config.stash[PASSED].append(item.nodeid)
    return report


@pytest.hookimpl(wrapper=True)
def pytest_make_collect_report(collector):
    report = yield
    if report.skipped:
        collector.config.stash[PROBLEMS].append(f"unexpected skip: {collector.nodeid} "
                                                f"({report.longrepr})")
    return report


def pytest_sessionfinish(session, exitstatus):
    config = session.config
    if exitstatus != pytest.ExitCode.OK or config.option.collectonly:
        return
    if not config.stash[PASSED]:
        config.stash[PROBLEMS].append("no test passed")
    if config.stash[PROBLEMS]:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter, config):
    counts, wanted = config.stash[COUNTS], TIERS[config.option.tier]
    terminalreporter.section("tiers")
    for name in ("unit", "replay", "integration", "local"):
        terminalreporter.write_line(f"{name}: {counts[name]} "
                                    + ("selected" if name in wanted else "not run"))
    for line in config.stash[PROBLEMS]:
        terminalreporter.write_line(f"RUN FAILED: {line}", red=True)

"""Check the rules in tests/conftest.py with missing prerequisites simulated.

    uv run --no-sync python scripts/release/check_tiers.py

No real service is used: a plugin replaces psycopg.connect and the application paths in every child
process. The project's integration tests never run here.
"""

import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

PLUGIN = '''
import os
from pathlib import Path
import psycopg
from migproto.apps.tickets import ticket_app
from migproto.core import config
from migproto.definitions import scenarios

GONE = os.environ["SIMULATE_MISSING"]
HERE = Path(__file__).parent

class Server:
    def __enter__(self): return self
    def __exit__(self, *exc): pass
    def execute(self, *args): return self
    def fetchone(self): return None if GONE == "seed" else (1,)

def connect(*args, **kwargs):
    if GONE in ("postgres", "everything"):
        raise psycopg.OperationalError("simulated: connection refused")
    return Server()

psycopg.connect = connect
saleor = HERE / ("absent" if GONE in ("saleor", "everything") else "saleor")
config.VENV_PY = saleor / "python"
ticket_app.VENV_PY = HERE / "saleor" / ("absent" if GONE in ("tickets", "everything") else "python")
for name in config.WORKTREES:
    config.WORKTREES[name] = saleor
if GONE == "everything":   # set before the tests import the modules that copy these paths
    config.VENDOR, config.RUNS = HERE / "absent", HERE / "no-runs"
'''

SMALL = '''
import psycopg, pytest
def test_plain(): pass
@pytest.mark.postgres
def test_postgres(): psycopg.connect()
@pytest.mark.seed
def test_seed(): psycopg.connect()
@pytest.mark.saleor
def test_saleor(): pass
@pytest.mark.tickets
def test_tickets(): pass
'''
SKIP = "import pytest\ndef test_plain(): pass\n"

# name, test file (None = the real tests/), missing item, arguments, exit code, text in the output
CASES = [
    ("real CPU tier with nothing available", None, "everything", ["--tier", "cpu"], 0, " passed"),
    ("real tests, no Postgres", None, "postgres", ["--tier", "integration"], 4, "postgres: no usable"),
    ("real tests, no seed", None, "seed", ["--tier", "integration"], 4, "seed: database migproto_seed"),
    ("real tests, no Saleor", None, "saleor", ["--tier", "integration"], 4, "saleor: "),
    ("real tests, no tickets environment", None, "tickets", ["--tier", "integration"], 4,
     "tickets: "),
    ("no --tier, no Postgres", None, "postgres", [], 4, "postgres: no usable"),
    ("integration, all present", SMALL, "", ["--tier", "integration"], 0, "4 passed"),
    ("-k cannot hide a missing item", SMALL, "saleor", ["--tier", "integration", "-k", "seed"], 4,
     "saleor: "),
    ("cpu needs nothing", SMALL, "postgres", ["--tier", "cpu"], 0, "1 passed"),
    ("missing local file", "import pytest\n@pytest.mark.local_artifacts('runs/none-such')\n"
     "def test_a(): pass\n", "", ["--tier", "local"], 4, "local_artifacts: runs/none-such"),
    ("undeclared Postgres", "import psycopg\ndef test_a():\n    try: psycopg.connect()\n"
     "    except Exception: pass\n", "", ["--tier", "cpu"], 1, "mark it postgres or seed"),
    ("skip in a test", SKIP + "def test_b(): pytest.skip('why')\n", "", [], 1, "unexpected skip"),
    ("skip marker", SKIP + "@pytest.mark.skip(reason='why')\ndef test_b(): pass\n", "", [], 1,
     "unexpected skip"),
    ("skipped module", "import pytest\npytest.skip('why', allow_module_level=True)\n", "", [], 5,
     "unexpected skip"),
    ("xfail", SKIP + "@pytest.mark.xfail\ndef test_b(): assert 0\n", "", [], 1, "xfail"),
    ("nothing selected", SMALL, "", ["--tier", "local"], 5, "5 deselected"),
    ("unknown marker", "import pytest\n@pytest.mark.postgress\ndef test_a(): pass\n", "", [], 4,
     "unknown markers: postgress"),
    ("failing test", "def test_a(): assert 0\n", "", ["--tier", "cpu"], 1, "1 failed"),
]


def run(tmp: Path, source: str | None, gone: str, args: list[str]) -> tuple[int, str]:
    (tmp / "saleor").mkdir()
    for name in ("python", "manage.py"):
        (tmp / "saleor" / name).touch()
    (tmp / "simulate_missing.py").write_text(PLUGIN)
    where = ROOT / "tests"
    if source is not None:
        where = tmp / "tests"
        where.mkdir()
        (where / "conftest.py").write_text((ROOT / "tests" / "conftest.py").read_text())
        (where / "test_small.py").write_text(source)
    env = {**os.environ, "SIMULATE_MISSING": gone, "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHONPATH": os.pathsep.join([str(tmp), str(ROOT)])}
    env.pop("PYTEST_ADDOPTS", None)
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "simulate_missing",
         str(where), *args], cwd=ROOT if source is None else tmp, env=env, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
    return done.returncode, done.stdout


def run_case(case: tuple) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as tmp:
        return run(Path(tmp), *case[1:4])


def main() -> int:
    bad = 0
    with ThreadPoolExecutor(4) as pool:   # each case has its own process and directory
        results = list(pool.map(run_case, CASES))
    for (name, _, _, _, code, text), (got, out) in zip(CASES, results):
        ok = got == code and text in out and (code != 4 or " passed" not in out)
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}: exit {got}")
        if not ok:
            print(f"     wanted exit {code} and {text!r}\n{out}")
    print(f"{len(CASES) - bad} of {len(CASES)} checks passed")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())

"""scripts/arc/run_batch.py must never reach Brev or change Slurm jobs."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "arc" / "run_batch.py"
spec = importlib.util.spec_from_file_location("arc_run_batch", SCRIPT)
arc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(arc)

SSH_CONFIG = "user tester\nidentityfile ~/key\n"


@pytest.fixture
def batch(tmp_path, monkeypatch):
    calls = []

    def run(cmd, *a, **k):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=SSH_CONFIG, stderr="")

    monkeypatch.setattr(arc.subprocess, "run", run)
    monkeypatch.setattr(arc, "ROOT", tmp_path)
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "x")
    (tmp_path / "serving.env").write_text("MIGPROTO_LLM_MODEL=q\nMIGPROTO_SERVING_FLAGS=--a b=c\n")
    (tmp_path / "endpoint.key").write_text("secret\n")
    b = arc.ArcBatch(arc.parse(["--node", "c1", "--login", "login", "--serving-dir",
                                str(tmp_path), "--until", "23:59"]))
    monkeypatch.setattr(b, "_tunnel_loop", lambda: None)
    monkeypatch.setattr(b, "healthy", lambda: True)
    monkeypatch.setattr(b, "batch", lambda: [])
    return b, calls


def test_no_brev_or_slurm_command_is_ever_run(batch):
    b, calls = batch
    assert b.main() == 0
    words = [str(w) for cmd in calls for w in cmd]
    assert calls[0][:2] == ["ssh", "-G"]                       # reads local config only
    assert not {"brev", "scp", "sbatch", "salloc", "scancel", "srun"} & set(words)
    assert len(calls) == 2 and calls[1][0].endswith("check_endpoint.sh")


def test_serving_record_is_loaded_and_the_key_is_not_logged(batch):
    b, _ = batch
    b.main()
    assert b.env["MIGPROTO_SERVING_FLAGS"] == "--a b=c"
    assert b.env["MIGPROTO_LLM_API_KEY"] == "secret" and "secret" not in b.log_path.read_text()
    assert not [k for k in b.env if k.startswith("LANGFUSE_")]


def test_no_review_starts_after_the_deadline(batch):
    b, _ = batch
    assert b.may_start()
    b.a.until = arc.dt.datetime.now() - arc.dt.timedelta(minutes=1)
    assert not b.may_start()

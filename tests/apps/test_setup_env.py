"""Setup checks with Docker and Postgres replaced by local mocks."""

import subprocess
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from migproto.apps.saleor import setup_env
from migproto.core import config


@pytest.mark.parametrize("name, parts", [
    ("posix", ("bin", "python")),
    ("nt", ("Scripts", "python.exe")),
])
def test_venv_python_layout(monkeypatch, tmp_path, name, parts):
    monkeypatch.setattr(config, "os", SimpleNamespace(name=name))
    assert config.venv_python(tmp_path) == tmp_path.joinpath(*parts)


INFO = ["docker", "info"]
COMPOSE_VERSION = ["docker", "compose", "version"]
COMPOSE_UP = ["docker", "compose", "up", "-d", "--wait"]


@pytest.mark.parametrize("commands, results, message", [
    ([INFO], [FileNotFoundError()], "Docker CLI not found"),
    ([INFO], [subprocess.CompletedProcess(INFO, 1, "", "daemon error")],
     "Docker daemon is unavailable"),
    ([INFO, COMPOSE_VERSION], [
        subprocess.CompletedProcess(INFO, 0, "", ""),
        subprocess.CompletedProcess(COMPOSE_VERSION, 1, "", "compose error"),
    ], "Docker Compose is unavailable"),
])
def test_services_report_docker_prerequisite_failures(monkeypatch, commands, results, message):
    run = Mock(side_effect=results)
    exists = Mock()
    monkeypatch.setattr(setup_env.subprocess, "run", run)
    monkeypatch.setattr(setup_env.db, "exists", exists)

    with pytest.raises(RuntimeError, match=message):
        setup_env.ensure_services(Mock())

    assert run.call_args_list == [
        call(cmd, cwd=None, env=None, capture_output=True, text=True) for cmd in commands
    ]
    exists.assert_not_called()


def test_services_start_compose_from_project_root_and_check_postgres(monkeypatch):
    commands = [INFO, COMPOSE_VERSION, COMPOSE_UP]
    run = Mock(side_effect=[subprocess.CompletedProcess(cmd, 0, "", "") for cmd in commands])
    exists = Mock(return_value=True)
    monkeypatch.setattr(setup_env.subprocess, "run", run)
    monkeypatch.setattr(setup_env.db, "exists", exists)

    setup_env.ensure_services(Mock())

    assert run.call_args_list == [
        call(INFO, cwd=None, env=None, capture_output=True, text=True),
        call(COMPOSE_VERSION, cwd=None, env=None, capture_output=True, text=True),
        call(COMPOSE_UP, cwd=config.ROOT, env=None, capture_output=True, text=True),
    ]
    exists.assert_called_once_with("postgres")

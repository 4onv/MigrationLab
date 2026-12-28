import pytest

from migproto.agents.client import tracing


@pytest.fixture(autouse=True)
def _default_token_policy(monkeypatch):
    monkeypatch.delenv("MIGPROTO_LLM_MAX_COMPLETION_TOKENS", raising=False)
    monkeypatch.delenv("MIGPROTO_LLM_COMPACT_RETRIES", raising=False)
    monkeypatch.setattr("migproto.agents.loop.SOLO_COMPACT", False)


@pytest.fixture(autouse=True)
def _no_real_langfuse(monkeypatch):
    """Keys exported in a developer shell must never send test reviews to Langfuse."""
    for name in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL",
                 "LANGFUSE_HOST", "LANGFUSE_TRACING_ENVIRONMENT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(tracing, "_client", None)

"""MIGPROTO_LLM_PROVIDER with mocked HTTP. No test contacts a provider."""

import json
import os

import pytest
import requests

from migproto.agents.client import compatible, llm as llm_module
from migproto.agents.prompts import roles
from migproto.agents.repair import context_tool, patch, sql_retry
from migproto.agents.topologies import swarm
from migproto.agents.client.budget import BudgetExceeded, PreDispatchBudgetRefusal, ReviewBudget
from migproto.agents.client.llm import LLM, LLMError, ValidationRetry

KEY = "sk-test-secret-1234"
URLS = {"ollama": "http://localhost:11434/v1", "openai": "https://api.openai.com/v1",
        "groq": "https://api.groq.com/openai/v1", "anthropic": "https://api.anthropic.com/v1/"}
USAGE = {"prompt_tokens": 20, "completion_tokens": 5, "total_tokens": 25}
SCHEMA = {"name": "x", "strict": True, "schema": {
    "type": "object", "properties": {"ok": {"type": "boolean"}},
    "required": ["ok"], "additionalProperties": False}}
VLLM_FIELDS = {"chat_template_kwargs", "thinking_token_budget"}


class Reply:
    def __init__(self, content='{"ok": true}', usage=USAGE, status=200, text="", finish="stop"):
        self.status_code, self.text = status, text
        self.body = {"choices": [{"message": {"content": content}, "finish_reason": finish}]}
        if usage is not None:
            self.body["usage"] = usage

    def json(self):
        return self.body


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in list(os.environ):
        if name.startswith("MIGPROTO_") or name.lower().endswith("_proxy"):
            monkeypatch.delenv(name)

    def refuse(*args, **kwargs):
        raise AssertionError("unexpected HTTP request")

    monkeypatch.setattr(requests, "post", refuse)
    monkeypatch.setattr(requests.Session, "request", refuse)


@pytest.fixture
def serve(monkeypatch):
    """Queue replies; returns the list of (url, kwargs) sent."""
    def start(*replies):
        sent, queue = [], iter(replies)

        def post(url, **kwargs):
            sent.append((url, kwargs))
            reply = next(queue)
            if isinstance(reply, Exception):
                raise reply
            return reply

        monkeypatch.setattr(requests, "post", post)
        return sent
    return start


@pytest.fixture
def configure(monkeypatch):
    def set_env(provider, **extra):
        env = {"PROVIDER": provider, "BASE_URL": URLS.get(provider, "https://example.test/v1"),
               "MODEL": "m", "API_KEY": KEY, "MAX_COMPLETION_TOKENS": "100", **extra}
        for name, value in env.items():
            name = name if name.startswith("MIGPROTO_") else f"MIGPROTO_LLM_{name}"
            if value is None:
                monkeypatch.delenv(name, raising=False)
            else:
                monkeypatch.setenv(name, value)
    return set_env


# --- the default path ---------------------------------------------------------------------

@pytest.mark.parametrize("explicit", [False, True])
def test_default_vllm_request_and_metadata_are_unchanged(monkeypatch, serve, explicit):
    if explicit:
        monkeypatch.setenv("MIGPROTO_LLM_PROVIDER", "vllm")
    monkeypatch.setenv("MIGPROTO_LLM_THINKING_BUDGET", "8")
    monkeypatch.setenv("MIGPROTO_LLM_MAX_COMPLETION_TOKENS", "15")
    count = Reply()
    count.body, count.raise_for_status = {"count": 10}, lambda: None
    sent = serve(count, Reply(usage={"prompt_tokens": 10, "completion_tokens": 2}))
    llm = LLM(model="m", api_key="k", timeout=5)
    assert llm.chat_json("s", "u", response_schema=SCHEMA) == {"ok": True}

    chat = ('{"model": "m", "messages": [{"role": "system", "content": "s"}, '
            '{"role": "user", "content": "u"}], "chat_template_kwargs": '
            '{"force_nonempty_content": true, "enable_thinking": true}')
    assert [url for url, _ in sent] == ["http://localhost:8000/tokenize",
                                        "http://localhost:8000/v1/chat/completions"]
    assert json.dumps(sent[0][1]["json"]) == chat + ', "add_generation_prompt": true}'
    assert json.dumps(sent[1][1]["json"]) == (
        chat + ', "temperature": 1.0, "top_p": 0.95, "response_format": '
        '{"type": "json_schema", "json_schema": ' + json.dumps(SCHEMA) + '}, '
        '"max_completion_tokens": 15, "thinking_token_budget": 8}')
    for _, kwargs in sent:
        assert list(kwargs) == ["headers", "json", "timeout"]
        assert kwargs["headers"] == {"Authorization": "Bearer k"}
    assert json.dumps(llm.serving_metadata()) == (
        '{"revision": null, "request_timeout_s": 5, "thinking_token_budget": 8, '
        '"max_completion_tokens": 15, "compact_retries": false, "serving_backend": "vllm", '
        '"serving_version": null, "serving_flags": null, "hardware": null, "driver": null, '
        '"cuda": null, "brev_instance": null, "prefix_caching": null, '
        '"reasoning_parser": "nemotron_v3"}')


def test_default_vllm_still_accepts_a_reply_without_usage(serve):
    serve(Reply(usage=None))
    llm = LLM(model="m")
    assert llm.chat_json("s", "u") == {"ok": True}
    assert llm.budget.unmetered_calls == 1


# --- requests -----------------------------------------------------------------------------

@pytest.mark.parametrize("name,limit,json_mode", [
    ("ollama", "max_tokens", True), ("openai", "max_completion_tokens", True),
    ("groq", "max_completion_tokens", True), ("anthropic", "max_tokens", False)])
def test_provider_request_has_only_common_fields(configure, serve, name, limit, json_mode):
    configure(name)
    sent = serve(Reply())
    llm, transcript = LLM(), []
    assert llm.chat_json("s", "u", transcript, response_schema=SCHEMA) == {"ok": True}
    [(url, kwargs)] = sent   # one request: no token-count call
    assert url == URLS[name].rstrip("/") + "/chat/completions"
    assert kwargs["headers"] == {"Authorization": f"Bearer {KEY}"}
    assert kwargs["allow_redirects"] is False
    payload = kwargs["json"]
    assert set(payload) == {"model", "messages", limit} | ({"response_format"} if json_mode else set())
    assert payload[limit] == 100 and not VLLM_FIELDS & set(payload)
    if json_mode:
        assert payload["response_format"] == {"type": "json_object"}
    assert json.dumps(SCHEMA["schema"], separators=(",", ":")) in payload["messages"][-1]["content"]
    assert transcript[0]["messages"] == payload["messages"]   # the record shows what was sent
    assert llm.budget.total_tokens == 25 and llm.budget.reserved_tokens == 0

    meta = llm.serving_metadata()
    assert meta["llm_provider"] == meta["serving_backend"] == name
    assert meta["reasoning_parser"] is None and meta["thinking_token_budget"] is None
    assert meta["structured_output"] == ("json_object" if json_mode else "prompt_only")
    assert KEY not in json.dumps([meta, transcript])


def test_sampling_is_sent_only_when_set(configure, serve):
    configure("openai", TEMPERATURE="0", TOP_P="0.5")
    sent = serve(Reply())
    LLM().chat_json("s", "u")
    assert sent[0][1]["json"]["temperature"] == 0 and sent[0][1]["json"]["top_p"] == 0.5
    configure("openai", TEMPERATURE=None, TOP_P=None)
    assert LLM().temperature is None and LLM().top_p is None


# --- configuration refused before dispatch --------------------------------------------------

@pytest.mark.parametrize("provider,extra,match", [
    ("OpenAI", {}, "must be one of"),
    ("mystery", {}, "must be one of"),
    ("openai", {"BASE_URL": None}, "BASE_URL is required"),
    ("openai", {"BASE_URL": "http://api.openai.com/v1"}, "https"),
    ("openai", {"BASE_URL": "api.openai.com/v1"}, "absolute"),
    ("openai", {"BASE_URL": "https://h:bad/v1"}, "invalid"),
    ("openai", {"BASE_URL": f"https://u:{KEY}@h/v1"}, "credentials"),
    ("openai", {"BASE_URL": f"https://h/v1?key={KEY}"}, "credentials"),
    ("groq", {"API_KEY": None}, "API_KEY is required"),
    ("groq", {"API_KEY": "unused"}, "API_KEY is required"),
    ("groq", {"API_KEY": KEY + "\n"}, "printable ASCII"),
    ("ollama", {"MAX_COMPLETION_TOKENS": None}, "MAX_COMPLETION_TOKENS is required"),
    ("ollama", {"THINKING_BUDGET": "4096"}, "THINKING_BUDGET"),
    ("ollama", {"REASONING": "true"}, "REASONING"),
    ("ollama", {"FORCE_NONEMPTY": "false"}, "FORCE_NONEMPTY"),
    ("ollama", {"MIGPROTO_REASONING_PARSER": "qwen3"}, "REASONING_PARSER"),
    ("ollama", {"MIGPROTO_PREFIX_CACHING": "true"}, "PREFIX_CACHING"),
    ("ollama", {"MIGPROTO_SERVING_BACKEND": "vllm"}, "SERVING_BACKEND"),
    ("anthropic", {"TEMPERATURE": "1.5"}, "between 0 and 1"),
    ("openai", {"TEMPERATURE": "nan"}, "between 0 and 2"),
    ("openai", {"TOP_P": "2"}, "TOP_P"),
])
def test_bad_configuration_is_refused(configure, provider, extra, match):
    configure(provider, **extra)
    with pytest.raises(compatible.ProviderConfigError, match=match) as refused:
        LLM()
    assert KEY not in str(refused.value)


def test_ollama_needs_no_key_and_loopback_may_use_http(configure):
    configure("ollama", API_KEY=None)
    assert LLM().api_key == "unused"
    configure("openai", BASE_URL="http://127.0.0.1:9/v1")
    assert LLM().provider.name == "openai"


@pytest.mark.parametrize("attribute,value", [("thinking_budget", 1024), ("max_completion", None)])
def test_settings_changed_after_construction_are_refused(configure, attribute, value):
    configure("openai")
    llm = LLM()
    setattr(llm, attribute, value)
    with pytest.raises(compatible.ProviderConfigError):
        llm.chat_json("s", "u")
    assert llm.budget.model_calls == 0


def test_a_schema_that_cannot_be_checked_is_refused(configure):
    configure("openai")
    llm = LLM()
    with pytest.raises(compatible.ProviderConfigError, match="pattern"):
        llm.chat_json("s", "u", response_schema={"schema": {"type": "string", "pattern": "a"}})
    assert llm.budget.model_calls == 0


def test_project_schemas_can_all_be_checked():
    plan = roles.plan_schema()
    found = [value for module in (roles, patch, sql_retry) for value in vars(module).values()
             if isinstance(value, dict) and isinstance(value.get("schema"), dict)]
    assert found
    edits = patch.schema({"stages": [{"id": "a", "kind": "sql", "sql": ["SELECT 1"]}]})
    for schema in [plan, context_tool.schema(plan), edits, swarm.select_schema(3), *found]:
        compatible.check_schema(schema["schema"])


# --- budget -------------------------------------------------------------------------------

def test_prompt_that_may_not_fit_is_refused_before_dispatch(configure):
    configure("openai")
    llm = LLM(budget=ReviewBudget(max_total_tokens=1000))
    with pytest.raises(PreDispatchBudgetRefusal) as refused:
        llm.chat_json("s", "é" * 500)   # 1000 bytes
    assert refused.value.limit == "tokens" and llm.budget.model_calls == 0


def test_output_cap_shrinks_to_the_remaining_tokens(configure, serve):
    configure("openai")
    sent = serve(Reply())
    messages = compatible.prepare([{"role": "system", "content": "s"},
                                   {"role": "user", "content": "u"}], None)
    bound = compatible.prompt_bound(messages)
    LLM(budget=ReviewBudget(max_total_tokens=bound + 7)).chat_json("s", "u")
    assert sent[0][1]["json"]["max_completion_tokens"] == 7


def test_call_limit_covers_retries(configure, serve):
    configure("openai")
    sent = serve(Reply("bad"), Reply("bad"))
    with pytest.raises(PreDispatchBudgetRefusal, match="model-call"):
        LLM(budget=ReviewBudget(max_model_calls=2)).chat_json("s", "u")
    assert len(sent) == 2


def test_server_over_its_reservation_stops_the_review(configure, serve):
    configure("openai")
    serve(Reply(usage={"prompt_tokens": 20, "completion_tokens": 9000}))
    with pytest.raises(BudgetExceeded, match="exceeded token reservation"):
        LLM().chat_json("s", "u")


@pytest.mark.parametrize("usage", [
    None, {}, {"total_tokens": 25}, {"prompt_tokens": 0, "completion_tokens": 5},
    {"prompt_tokens": 20}, {"prompt_tokens": "20", "completion_tokens": 5},
    {"prompt_tokens": 20, "completion_tokens": 5, "total_tokens": 1}])
def test_missing_usage_stops_the_review(configure, serve, usage):
    configure("groq")
    sent = serve(Reply(usage=usage))
    llm, transcript = LLM(), []
    with pytest.raises(compatible.MissingUsage, match="usable token usage"):
        llm.chat_json("s", "u", transcript)
    assert len(sent) == 1 and len(transcript) == 1
    assert transcript[0]["response"] == '{"ok": true}' and not transcript[0]["schema_valid"]
    budget = llm.budget
    assert budget.unmetered_calls == 1 and budget.unmetered_reserved_tokens > 100
    assert budget.reserved_tokens == budget.valid_proposals == 0
    with pytest.raises(BudgetExceeded, match="usable token usage"):   # nothing more is sent
        llm.chat_json("s", "again")
    assert len(sent) == 1


# --- replies and retries --------------------------------------------------------------------

def test_reply_is_checked_locally_and_retried(configure, serve):
    configure("anthropic")
    sent = serve(Reply('{"ok": 1}'), Reply(""), Reply('```json\n{"ok": true}\n```'))
    llm, transcript, history = LLM(), [], []
    assert llm.chat_json("s", "u", transcript, response_schema=SCHEMA, history=history) == {"ok": True}
    assert "reply.ok must be of type boolean" in transcript[0]["error"]
    assert [r["schema_valid"] for r in transcript] == [False, False, True]
    last = sent[2][1]["json"]["messages"]
    assert all(m["content"] for m in last)   # no empty assistant turn
    assert sum("JSON Schema" in m["content"] for m in last) == 1
    assert [m["content"] for m in history[:2]] == ["s", "u"]   # the note stays out of history
    assert llm.budget.model_calls == 3 and llm.budget.total_tokens == 75


def test_special_retry_accepts_a_fenced_reply(configure, serve):
    configure("anthropic")
    sent = serve(Reply('{"ok": true}'), Reply('```json\n{"sql": "SELECT 1"}\n```'))
    metadata = {}

    def reject(obj):
        raise ValueError("bad sql")

    retry = ValidationRetry([{"role": "user", "content": "fix"}], sql_retry.SCHEMA,
                            lambda obj: {"fixed": obj["sql"]}, metadata)
    assert LLM().chat_json("s", "u", validator=reject, response_schema=SCHEMA,
                           retry_strategy=lambda obj, exc: retry) == {"fixed": "SELECT 1"}
    assert "draft_reply_sha256" in metadata
    assert '"sql"' in sent[1][1]["json"]["messages"][-1]["content"]


def test_failures_are_retried_reserved_and_do_not_leak_the_key(configure, serve):
    configure("openai")
    sent = serve(Reply(status=429, text=f"slow down {KEY}"),
                 requests.ConnectionError(f"reset {KEY}"),
                 Reply(status=401, text="Incorrect API key provided: sk-te**1234"))
    llm, transcript = LLM(), []
    with pytest.raises(LLMError, match="HTTP 401") as failed:
        llm.chat_json("s", "u", transcript)
    assert len(sent) == 3 and llm.budget.unmetered_calls == 3
    assert llm.budget.unmetered_reserved_tokens > 300
    text = json.dumps(transcript) + str(failed.value)
    assert KEY not in text and "1234" not in text and "[redacted]" in text


def test_calls_are_traced_with_the_sent_messages(configure, serve, monkeypatch):
    configure("openai")
    sent, traced = serve(Reply()), []
    real = llm_module.tracing.generation

    def generation(name, model, params, messages):
        traced.append((params, messages))
        return real(name, model, params, messages)

    monkeypatch.setattr(llm_module.tracing, "generation", generation)
    LLM().chat_json("s", "u")
    assert traced[0][1] == sent[0][1]["json"]["messages"]
    assert traced[0][0]["temperature"] is None


@pytest.mark.parametrize("value,schema,error", [
    (True, {"type": "integer"}, "type integer"),
    (None, {"type": ["string", "null"]}, None),
    (1, {"enum": [True]}, "one of"),
    ([], {"type": "array", "minItems": 1}, "at least 1"),
    ("", {"type": "string", "minLength": 1}, "at least 1"),
    (-1, {"type": "integer", "minimum": 0}, "at least 0"),
    ({"a": 1}, {"type": "object", "additionalProperties": False}, "unexpected field"),
    ({}, {"anyOf": [{"type": "string"}, {"required": ["a"]}]}, "no allowed shape"),
    ([{"a": 1}], {"items": {"properties": {"a": {"const": 2}}}}, r"reply\[0\]\.a must be 2"),
])
def test_check_reply(value, schema, error):
    compatible.check_schema(schema)
    if error is None:
        compatible.check_reply(value, schema)
    else:
        with pytest.raises(ValueError, match=error):
            compatible.check_reply(value, schema)

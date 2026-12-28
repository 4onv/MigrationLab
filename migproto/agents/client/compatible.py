"""Opt-in Chat Completions providers for the budgeted client in llm.py.

`MIGPROTO_LLM_PROVIDER` selects one. Unset or `vllm` returns None, and llm.py then behaves
exactly as it does without this module. Tested with mocked HTTP only; see
docs/release/v0.1.0/providers.md.
"""

import json
import math
import os
from dataclasses import dataclass
from urllib.parse import urlsplit

from .budget import BudgetExceeded

ENV = "MIGPROTO_LLM_PROVIDER"
# Tokens reserved on top of the prompt's bytes for text the provider's template adds.
TEMPLATE_ALLOWANCE = 256
# Settings only vLLM honours. Ignoring one would misreport what a run used.
VLLM_ONLY = ("MIGPROTO_LLM_THINKING_BUDGET", "MIGPROTO_LLM_REASONING",
             "MIGPROTO_LLM_FORCE_NONEMPTY", "MIGPROTO_REASONING_PARSER",
             "MIGPROTO_PREFIX_CACHING", "MIGPROTO_BREV_INSTANCE")
SCHEMA_KEYWORDS = {"anyOf", "const", "enum", "type", "properties", "required",
                   "additionalProperties", "items", "minItems", "minLength", "minimum"}
TYPES = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool,
         "null": type(None)}


class ProviderConfigError(ValueError):
    """The provider settings are unknown, incomplete or incompatible. Nothing was sent."""


class MissingUsage(BudgetExceeded):
    """A reply without usable token usage. It cannot be metered, so the review stops."""


@dataclass(frozen=True)
class Provider:
    name: str
    limit_field: str         # the output cap this endpoint honours
    json_mode: bool          # accepts response_format {"type": "json_object"}
    hosted: bool = True      # needs a real key, and HTTPS unless on loopback
    max_temperature: float = 2.0

    def payload(self, model: str, messages: list[dict], limit: int,
                temperature: float | None, top_p: float | None) -> dict:
        body = {"model": model, "messages": messages, self.limit_field: limit}
        if temperature is not None:
            body["temperature"] = temperature
        if top_p is not None:
            body["top_p"] = top_p
        if self.json_mode:
            body["response_format"] = {"type": "json_object"}
        return body

    def metadata(self) -> dict:
        return {
            "llm_provider": self.name,
            "serving_backend": self.name,
            "reasoning_parser": None,
            "structured_output": "json_object" if self.json_mode else "prompt_only",
            "output_limit_field": self.limit_field,
            "prompt_token_count": "utf8_bytes_plus_allowance",
        }


PROVIDERS = {p.name: p for p in (
    Provider("ollama", "max_tokens", True, hosted=False),
    Provider("openai", "max_completion_tokens", True),
    Provider("groq", "max_completion_tokens", True),
    Provider("anthropic", "max_tokens", False, max_temperature=1.0),
)}


def from_env() -> Provider | None:
    name = os.environ.get(ENV) or "vllm"
    if name == "vllm":
        return None
    if name not in PROVIDERS:
        raise ProviderConfigError(f"{ENV} must be one of vllm, {', '.join(PROVIDERS)}")
    return PROVIDERS[name]


def check_settings(provider: Provider, base_url: str | None, api_key: str | None,
                   max_completion: int | None, temperature: float | None,
                   top_p: float | None) -> None:
    """Refuse settings this provider cannot honour. Messages never include the key or URL."""
    def refuse(reason: str):
        raise ProviderConfigError(f"{ENV}={provider.name}: {reason}")

    unsupported = [name for name in VLLM_ONLY if os.environ.get(name)]
    if unsupported:
        refuse(f"unset {', '.join(unsupported)}; only vLLM supports them")
    if os.environ.get("MIGPROTO_SERVING_BACKEND") not in (None, "", provider.name):
        refuse("MIGPROTO_SERVING_BACKEND names a different backend")
    if not base_url:
        refuse("MIGPROTO_LLM_BASE_URL is required")
    try:
        url = urlsplit(base_url)
        host, _ = url.hostname, url.port
    except ValueError:
        refuse("the base URL is invalid")
    if url.scheme not in ("http", "https") or not host:
        refuse("the base URL must be an absolute http or https URL")
    # The base URL is recorded with each run.
    if url.username is not None or url.password is not None or url.query or url.fragment:
        refuse("the base URL must not contain credentials, a query or a fragment")
    if provider.hosted:
        if url.scheme != "https" and host not in ("localhost", "127.0.0.1", "::1"):
            refuse("the base URL must use https")
        if not api_key or api_key == "unused":
            refuse("MIGPROTO_LLM_API_KEY is required")
    # requests quotes an invalid header value, and so the key, in its error.
    if api_key and not all("!" <= c <= "~" for c in api_key):
        refuse("MIGPROTO_LLM_API_KEY must be printable ASCII without spaces")
    if max_completion is None:
        refuse("MIGPROTO_LLM_MAX_COMPLETION_TOKENS is required, so that every call is "
               "reserved against the token budget before it is sent")
    for name, value, high in (("MIGPROTO_LLM_TEMPERATURE", temperature, provider.max_temperature),
                              ("MIGPROTO_LLM_TOP_P", top_p, 1.0)):
        if value is not None and not (math.isfinite(value) and 0 <= value <= high):
            refuse(f"{name} must be between 0 and {high:g}")


def optional_float(name: str) -> float | None:
    raw = os.environ.get(name)
    return float(raw) if raw else None


def prepare(messages: list[dict], schema: dict | None) -> list[dict]:
    """The messages to send. The schema goes in the text because the server does not enforce it."""
    if schema:
        check_schema(schema["schema"])
    # Some endpoints refuse an empty assistant turn, which an empty reply leaves in a retry.
    sent = [m for m in messages if m["role"] != "assistant" or m["content"]]
    note = "Return exactly one JSON object and no other text."
    if schema:
        note += " It must match this JSON Schema:\n" + json.dumps(
            schema["schema"], ensure_ascii=False, separators=(",", ":"))
    return sent[:-1] + [{**sent[-1], "content": sent[-1]["content"] + "\n\n" + note}]


def prompt_bound(messages: list[dict]) -> int:
    """A deliberately high prompt estimate: one token per UTF-8 byte, plus an allowance.

    These endpoints share no way to count tokens first. finish_call still stops the review if
    a reply reports more than was reserved."""
    packed = json.dumps(messages, ensure_ascii=False)
    return len(packed.encode("utf-8", "surrogatepass")) + TEMPLATE_ALLOWANCE


def usable_usage(usage) -> dict | None:
    """The reply's usage, or None when it cannot be trusted to meter the call."""
    if not isinstance(usage, dict):
        return None
    prompt, completion = usage.get("prompt_tokens"), usage.get("completion_tokens")
    if type(prompt) is not int or type(completion) is not int or prompt <= 0 or completion < 0:
        return None
    total = usage.get("total_tokens")
    if total is not None and (type(total) is not int or total < prompt + completion):
        return None
    return usage


def http_error(status: int, text: str, api_key: str) -> str:
    if status in (401, 403):   # these bodies can quote part of the key
        return f"HTTP {status}: provider refused the credentials (body withheld)"
    return f"HTTP {status}: {redact(text, api_key)[:500]}"


def redact(text: str, api_key: str) -> str:
    return text.replace(api_key, "[redacted]") if api_key != "unused" else text


def check_schema(schema: dict) -> None:
    """Refuse a schema that `check_reply` cannot fully check, before anything is sent."""
    unknown = schema.keys() - SCHEMA_KEYWORDS
    if unknown:
        raise ProviderConfigError(f"response schema uses unsupported keywords: {sorted(unknown)}")
    kinds = schema.get("type", [])
    if any(k not in TYPES for k in ([kinds] if isinstance(kinds, str) else kinds)):
        raise ProviderConfigError(f"response schema uses an unsupported type: {kinds}")
    if schema.get("additionalProperties", True) not in (True, False):
        raise ProviderConfigError("response schema uses a schema for additionalProperties")
    for child in [*schema.get("anyOf", ()), *schema.get("properties", {}).values(),
                  *([schema["items"]] if "items" in schema else ())]:
        check_schema(child)


def check_reply(value, schema: dict, path: str = "reply") -> None:
    """Raise ValueError naming the first place where a reply breaks the response schema."""
    if "anyOf" in schema:
        errors = []
        for option in schema["anyOf"]:
            try:
                check_reply(value, option, path)
                break
            except ValueError as exc:
                errors.append(str(exc))
        else:
            raise ValueError(f"{path} matches no allowed shape ({'; '.join(errors)})")
    if "const" in schema and not _same(value, schema["const"]):
        raise ValueError(f"{path} must be {json.dumps(schema['const'])}")
    if "enum" in schema and not any(_same(value, v) for v in schema["enum"]):
        raise ValueError(f"{path} must be one of {json.dumps(schema['enum'])}")
    kinds = schema.get("type")
    if kinds is not None:
        kinds = [kinds] if isinstance(kinds, str) else kinds
        if type(value) not in [TYPES[k] for k in kinds]:
            raise ValueError(f"{path} must be of type {' or '.join(kinds)}")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        missing = [k for k in schema.get("required", ()) if k not in value]
        if missing:
            raise ValueError(f"{path} is missing {', '.join(missing)}")
        for key, item in value.items():
            if key in props:
                check_reply(item, props[key], f"{path}.{key}")
            elif schema.get("additionalProperties", True) is False:
                raise ValueError(f"{path} has an unexpected field {key!r}")
    elif isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            raise ValueError(f"{path} needs at least {schema['minItems']} items")
        for i, item in enumerate(value):
            check_reply(item, schema.get("items", {}), f"{path}[{i}]")
    elif isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            raise ValueError(f"{path} needs at least {schema['minLength']} characters")
    elif type(value) is int and value < schema.get("minimum", value):
        raise ValueError(f"{path} must be at least {schema['minimum']}")


def _same(a, b) -> bool:
    return type(a) is type(b) and a == b   # True is not 1

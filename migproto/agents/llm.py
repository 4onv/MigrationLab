"""Budgeted OpenAI-compatible client for the shared vLLM deployment."""

import json
import os
import re
import time
from collections.abc import Callable

import requests

from . import tracing
from .budget import BudgetExceeded, PreDispatchBudgetRefusal, ReviewBudget


class LLMError(RuntimeError):
    pass


class LLM:
    def __init__(self, base_url: str | None = None, model: str | None = None,
                 api_key: str | None = None, timeout: int | None = None,
                 budget: ReviewBudget | None = None):
        self.base_url = (base_url or os.environ.get("MIGPROTO_LLM_BASE_URL")
                         or "http://localhost:8000/v1").rstrip("/")
        self.model = model or os.environ.get("MIGPROTO_LLM_MODEL")
        if not self.model:
            raise LLMError("MIGPROTO_LLM_MODEL is required for live model reviews")
        self.api_key = api_key or os.environ.get("MIGPROTO_LLM_API_KEY") or "unused"
        self.timeout = timeout or int(os.environ.get("MIGPROTO_LLM_TIMEOUT", "600"))
        self.budget = budget or ReviewBudget()
        self.temperature = float(os.environ.get("MIGPROTO_LLM_TEMPERATURE", "1.0"))
        self.top_p = float(os.environ.get("MIGPROTO_LLM_TOP_P", "0.95"))
        self.reasoning_enabled = _env_bool("MIGPROTO_LLM_REASONING", True)
        self.force_nonempty_content = _env_bool("MIGPROTO_LLM_FORCE_NONEMPTY", True)
        self.compact_retries = _env_bool("MIGPROTO_LLM_COMPACT_RETRIES", False)
        # vLLM's per-request cap on reasoning tokens; unset sends nothing (uncapped).
        budget_env = os.environ.get("MIGPROTO_LLM_THINKING_BUDGET")
        self.thinking_budget = int(budget_env) if budget_env else None
        limit = os.environ.get("MIGPROTO_LLM_MAX_COMPLETION_TOKENS")
        self.max_completion = int(limit) if limit else None
        if self.max_completion is not None and self.max_completion <= 0:
            raise ValueError("MIGPROTO_LLM_MAX_COMPLETION_TOKENS must be positive")
        self.trace_name = "llm"  # set by the controller to the current role

    def serving_metadata(self) -> dict:
        env = os.environ
        return {
            "revision": env.get("MIGPROTO_LLM_REVISION"),
            "request_timeout_s": self.timeout,
            "thinking_token_budget": self.thinking_budget,
            "max_completion_tokens": self.max_completion,
            "compact_retries": self.compact_retries,
            "serving_backend": env.get("MIGPROTO_SERVING_BACKEND", "vllm"),
            "serving_version": env.get("MIGPROTO_SERVING_VERSION"),
            "serving_flags": env.get("MIGPROTO_SERVING_FLAGS"),
            "hardware": env.get("MIGPROTO_SERVING_HARDWARE"),
            "driver": env.get("MIGPROTO_SERVING_DRIVER"),
            "cuda": env.get("MIGPROTO_SERVING_CUDA"),
            "brev_instance": env.get("MIGPROTO_BREV_INSTANCE"),
            "prefix_caching": _env_optional_bool("MIGPROTO_PREFIX_CACHING"),
            "reasoning_parser": env.get("MIGPROTO_REASONING_PARSER", "nemotron_v3"),
        }

    def _prompt_tokens(self, chat: dict) -> int:
        """Count the same templated conversation that vLLM will generate from."""
        self.budget.check_call()
        try:
            response = requests.post(
                self.base_url.removesuffix("/v1") + "/tokenize",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={**chat, "add_generation_prompt": True},
                timeout=min(self.timeout, self.budget.remaining_wall()),
            )
            response.raise_for_status()
            count = response.json()["count"]
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            raise LLMError(f"vLLM prompt token count failed: {exc}") from exc
        if type(count) is not int or count <= 0:
            raise LLMError("vLLM returned an invalid prompt token count")
        return count

    def chat_json(self, system: str, user: str, transcript: list | None = None,
                  retries: int = 2, validator: Callable[[dict], dict] | None = None,
                  response_schema: dict | None = None,
                  history: list[dict] | None = None) -> dict:
        if history is None:
            messages = [{"role": "system", "content": system},
                        {"role": "user", "content": user}]
        else:
            if not history:
                history.append({"role": "system", "content": system})
            history.append({"role": "user", "content": user})
            messages = history
        original = messages
        last_err = None
        transport_failed = False
        for attempt in range(retries + 1):
            chat = {
                "model": self.model,
                "messages": messages,
                "chat_template_kwargs": {
                    "force_nonempty_content": self.force_nonempty_content,
                    "enable_thinking": self.reasoning_enabled,
                },
            }
            try:
                prompt = self._prompt_tokens(chat) if self.max_completion else 0
                reserved = self.budget.begin_call(prompt, self.max_completion)
            except PreDispatchBudgetRefusal as exc:
                if transport_failed:
                    # Running an earlier draft would hide a failed generation request.
                    raise BudgetExceeded(str(exc)) from exc
                raise
            t0 = time.monotonic()
            usage = None
            content = ""
            reasoning = None
            finish_reason = None
            call_err = None  # why this request failed; None once the reply validated
            budget_err = None
            valid = False
            trace_cm = tracing.generation(
                self.trace_name, self.model,
                {"temperature": self.temperature, "top_p": self.top_p,
                 "thinking_token_budget": self.thinking_budget, "attempt": attempt},
                messages)
            trace = trace_cm.__enter__()
            try:
                payload = {
                    **chat,
                    "temperature": self.temperature,
                    "top_p": self.top_p,
                    "response_format": (
                        {"type": "json_schema", "json_schema": response_schema}
                        if response_schema else {"type": "json_object"}
                    ),
                }
                if reserved:
                    payload["max_completion_tokens"] = reserved - prompt
                if self.reasoning_enabled and self.thinking_budget is not None:
                    payload["thinking_token_budget"] = self.thinking_budget
                resp = requests.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json=payload,
                    timeout=max(1.0, min(self.timeout, self.budget.remaining_wall())),
                )
                elapsed = round(time.monotonic() - t0, 3)
                if resp.status_code != 200:
                    transport_failed = True
                    last_err = call_err = f"HTTP {resp.status_code}: {resp.text[:500]}"
                    _record(transcript, attempt, messages, None, None, elapsed, last_err, False)
                    continue
                call_err = "invalid reply"
                body = resp.json()
                usage = body.get("usage")
                choice = body["choices"][0]
                finish_reason = choice.get("finish_reason")
                message = choice["message"]
                content = message.get("content") or ""
                # vLLM's reasoning parser returns reasoning_content; Ollama returns reasoning.
                reasoning = message.get("reasoning_content") or message.get("reasoning")
                obj = parse_json(content)
                if validator:
                    obj = validator(obj)
                call_err = None
                _record(transcript, attempt, messages, content, usage, elapsed, None, True,
                        reasoning, finish_reason)
                valid = True
            except requests.RequestException as exc:
                transport_failed = True
                elapsed = round(time.monotonic() - t0, 3)
                last_err = call_err = f"request failed: {exc}"
                _record(transcript, attempt, messages, None, None, elapsed, last_err, False)
                # No reply to correct: retry the same request without an extra turn.
                continue
            except (KeyError, TypeError, ValueError) as exc:
                elapsed = round(time.monotonic() - t0, 3)
                if getattr(exc, "advisory", False) and attempt == retries:
                    # Only an advisory pre-check failed (every hard check passed first) and
                    # no retry is left: hand the plan to the runner, which decides.
                    note = f"advisory pre-check not met on the final retry: {exc}"
                    call_err, budget_err = None, note
                    _record(transcript, attempt, messages, content, usage, elapsed, note, True,
                            reasoning, finish_reason)
                    valid = True
                else:
                    last_err = call_err = str(exc)
                    _record(transcript, attempt, messages, content, usage, elapsed, last_err, False,
                            reasoning, finish_reason)
            finally:
                elapsed = round(time.monotonic() - t0, 3)
                try:
                    self.budget.finish_call(usage, elapsed, valid, reserved)
                except BudgetExceeded as exc:
                    budget_err = str(exc)
                    raise
                finally:
                    usage_details = ({"input": usage.get("prompt_tokens") or 0,
                                      "output": usage.get("completion_tokens") or 0}
                                     if isinstance(usage, dict) else None)
                    level = "ERROR" if call_err else "WARNING" if budget_err else "DEFAULT"
                    tracing.update(trace, output=content or None, usage_details=usage_details,
                                   metadata={"reasoning": reasoning, "seconds": elapsed},
                                   level=level, status_message=call_err or budget_err)
                    trace_cm.__exit__(None, None, None)
            if valid:
                if history is not None:
                    history.append({"role": "assistant", "content": content})
                return obj
            if attempt < retries:
                messages = _retry_messages(original if self.compact_retries else messages,
                                           content, last_err,
                                           truncated=self.compact_retries and finish_reason == "length")
        raise LLMError(last_err or "no response")


def _retry_messages(messages: list[dict], content: str, error: str, *, truncated: bool) -> list[dict]:
    if truncated:
        # A partial response can fill the remaining context. Reissue the task
        # without modifying the history or the recorded failed request.
        instruction = ("Your previous reply reached the output limit. Return a shorter, "
                       "complete JSON object matching the requested schema.")
        return messages[:-1] + [{"role": "user", "content": messages[-1]["content"] + "\n\n" + instruction}]
    return messages + [
        {"role": "assistant", "content": content},
        {"role": "user", "content": f"The response was invalid ({error}). "
                                    "Reply with one valid JSON object matching the requested schema."},
    ]


def _record(transcript: list | None, attempt: int, messages: list, response: str | None,
            usage: dict | None, seconds: float, error: str | None, schema_valid: bool,
            reasoning: str | None = None, finish_reason: str | None = None) -> None:
    if transcript is not None:
        transcript.append({
            "attempt": attempt,
            "messages": list(messages),
            "response": response,
            "reasoning_content": reasoning,
            "seconds": seconds,
            "usage": usage,
            # Why generation stopped ("length" = cut off); None when there was no reply.
            "finish_reason": finish_reason,
            "error": error,
            "schema_valid": schema_valid,
        })


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    return default if raw is None else raw.lower() in {"1", "true", "yes", "on"}


def _env_optional_bool(name: str) -> bool | None:
    return None if name not in os.environ else _env_bool(name, False)


def parse_json(text: str) -> dict:
    text = text.strip()
    if not text:
        raise ValueError("empty message.content")
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("no JSON object found")
        obj = json.loads(text[start:end + 1])
    if not isinstance(obj, dict):
        raise ValueError("top-level JSON must be an object")
    return obj

"""Offline stand-in for an OpenAI-compatible chat-completions provider: the mock of the DeepSeek comparator
(ORACLE-NONCL-PREP; DD-006 C2). Registers the Inspect model API `mockcompat`.

It is Inspect's mockllm (same `custom_outputs` callable, scripts/run_classification.py `mock_outputs`) with two
differences that let the comparator's real capture path run without network or key:
- the model call it returns carries a raw response in the provider's documented chat-completions shape (id, object,
  created, model, system_fingerprint, choices[].finish_reason, usage), which the mock output generator leaves in
  `ModelOutput.metadata[RAW_KEY]`; with log_model_api=True Inspect keeps it in the sample's model event, where
  `oracle_cls.noncl.response_markers` reads it exactly as on a real run;
- a MockRateLimitError raised by the generator (a simulated HTTP 429) is classified as a rate-limit retry, as Inspect's
  OpenAI-compatible provider classifies a real 429 (`openai_classify_retry`), so the retry loop of Inspect's Model runs
  for real (with a short fixed wait instead of the exponential backoff).
The logged request is mockllm's (model + messages), not a provider request: the request check of review §6 runs on
real runs only (and in the provider test, tests/test_noncl_prep.py, once the openai package is installed).
"""
from __future__ import annotations

import time
import uuid

from inspect_ai.model import GenerateConfig, ModelCall, ModelOutput, RetryDecision, modelapi
from inspect_ai.model._providers.mockllm import MockLLM
from tenacity.wait import wait_fixed

RAW_KEY = "_mockcompat_raw_response"
FINISH = {"content_filter": "content_filter", "max_tokens": "length", "model_length": "length"}


class MockRateLimitError(Exception):
    """A simulated HTTP 429 (rate limit reached)."""


def raw_response(output: ModelOutput, served: str, fingerprint: str | None) -> dict:
    """Documented response shape of the provider's chat completions (DD-006 S5), filled from a mock output."""
    stop = output.stop_reason
    u = output.usage
    return {
        "id": f"mockcompat-{uuid.uuid4().hex[:12]}", "object": "chat.completion", "created": int(time.time()),
        "model": served, "system_fingerprint": fingerprint,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": output.completion},
                     "finish_reason": FINISH.get(stop, "stop"), "logprobs": None}],
        "usage": ({"prompt_tokens": u.input_tokens, "completion_tokens": u.output_tokens,
                   "total_tokens": u.total_tokens} if u is not None else None),
    }


@modelapi(name="mockcompat")
class MockCompatAPI(MockLLM):
    async def generate(self, input, tools, tool_choice, config: GenerateConfig):  # noqa: A002
        res = await super().generate(input, tools, tool_choice, config)
        output, call = res if isinstance(res, tuple) else (res, None)
        md = dict(output.metadata or {})
        raw = md.pop(RAW_KEY, None)
        output.metadata = md or None
        if raw is not None:
            call = ModelCall.create(call.request if call is not None else {}, raw)
        return (output, call) if call is not None else output

    def should_retry(self, ex: Exception) -> bool | RetryDecision:
        if isinstance(ex, MockRateLimitError):
            return RetryDecision.rate_limit()
        return super().should_retry(ex)

    def retry_wait(self):
        return wait_fixed(0.05)

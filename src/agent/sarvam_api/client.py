"""The only code that talks to Sarvam.

Costs are in rupees before GST. When a cost is uncertain it is counted high,
so the real spend should never be more than the recorded one.
"""
import json
import logging
import random
import threading
import time
from dataclasses import dataclass

import httpx

from .budget import Budget

API = "https://api.sarvam.ai/v2"
TRIES = 3
LONGEST_WAIT = 30.0
IMAGE_TOKENS = 1200  # gemma4 uses at most 1,120 for one image

log = logging.getLogger(__name__)

_RETRY = {429: "Sarvam is limiting requests. Try again in a minute.",
          500: "Sarvam had a problem.", 502: "Sarvam had a problem.",
          503: "The model is busy. Try again shortly.", 504: "Sarvam took too long."}
_NOT_CHARGED = (429, 503)  # turned away before the model ran
_STOP = {401: "Sarvam did not accept the API key.", 402: "There are no Sarvam credits left.",
         403: "Sarvam did not accept the API key."}


class SarvamError(Exception):
    pass


class BadOutput(SarvamError):
    """The model replied, but the reply was empty, cut off or broken."""


class Rejected(SarvamError):
    """Sarvam would not take this request, for example because it was too big."""


@dataclass(frozen=True)
class ChatResult:
    content: str
    tool_calls: list[dict]
    finish_reason: str
    cost: float


class SarvamClient:
    """Can be used by several threads at once."""

    def __init__(self, api_key: str, budget: Budget, transport=None, sleep=time.sleep):
        self.budget = budget
        self._sleep = sleep
        self._prices: dict[str, dict] | None = None
        self._asking_prices = threading.Lock()
        self._http = httpx.Client(timeout=120, transport=transport,
                                  headers={"Authorization": f"Bearer {api_key}"})

    def chat(self, model: str, messages: list[dict], *, max_tokens: int, tools=None,
             tool_choice=None, response_format=None, reasoning_effort=None) -> ChatResult:
        options = {"tools": tools, "tool_choice": tool_choice,
                   "response_format": response_format, "reasoning_effort": reasoning_effort}
        body = {"model": model, "messages": messages, "max_tokens": max_tokens,
                **{name: value for name, value in options.items() if value is not None}}
        estimate = self.estimate(model, messages, max_tokens=max_tokens, tools=tools,
                                 response_format=response_format)
        return self._send(model, body, estimate)

    def estimate(self, model: str, messages: list[dict], *, max_tokens: int,
                 tools=None, response_format=None) -> float:
        """The most a call should cost, assuming the longest possible reply."""
        tokens = 0.0
        for message in messages:
            content = message.get("content")
            for part in content if isinstance(content, list) else [content]:
                is_image = isinstance(part, dict) and part.get("type") == "image_url"
                tokens += IMAGE_TOKENS if is_image else _text_tokens(part)
            tokens += _text_tokens(message.get("tool_calls"))
        tokens += _text_tokens(tools) + _text_tokens(response_format)
        return self._cost(model, tokens, max_tokens)

    def _send(self, model: str, body: dict, estimate: float) -> ChatResult:
        problem = ""
        for attempt in range(TRIES):
            wait = random.uniform(0.5, 1) * 2 ** (attempt + 1)
            with self.budget.hold(estimate):  # not while waiting to try again
                try:
                    reply = self._http.post(f"{API}/chat/completions", json=body)
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    problem = "Could not reach Sarvam. Check your internet connection."
                except httpx.TransportError:
                    # The call may have gone through and been charged.
                    self.budget.record(estimate)
                    problem = "Sarvam's reply did not arrive."
                else:
                    if reply.status_code == 200:
                        return self._read(model, reply, estimate)
                    log.info("%s: HTTP %s on try %s", model, reply.status_code, attempt + 1)
                    if reply.status_code in _STOP:
                        raise SarvamError(_STOP[reply.status_code])
                    if reply.status_code not in _RETRY:
                        raise Rejected(f"Sarvam rejected the request (HTTP {reply.status_code}).")
                    if reply.status_code not in _NOT_CHARGED:
                        self.budget.record(estimate)
                    problem = _RETRY[reply.status_code]
                    asked = reply.headers.get("Retry-After", "")
                    if asked.isdecimal():
                        wait = min(float(asked), LONGEST_WAIT)
            if attempt + 1 < TRIES:
                self._sleep(wait)
        raise SarvamError(problem)

    def _read(self, model: str, reply: httpx.Response, estimate: float) -> ChatResult:
        try:
            data = reply.json()
        except ValueError:
            data = {}
        data = data if isinstance(data, dict) else {}
        try:
            used = data["usage"]["prompt_tokens"], data["usage"]["completion_tokens"]
            cost = self._cost(model, *used)
        except (KeyError, TypeError):
            used, cost = ("unknown", "unknown"), estimate
        self.budget.record(cost)
        log.info("%s: %s tokens in, %s out, ₹%.4f", model, *used, cost)

        try:
            choice = data["choices"][0]
            message, finish_reason = choice["message"], choice["finish_reason"]
            content, tool_calls = message.get("content") or "", message.get("tool_calls") or []
        except (KeyError, IndexError, TypeError, AttributeError):
            raise BadOutput(f"{model} sent a reply that can't be read.") from None
        if finish_reason not in ("stop", "tool_calls"):
            raise BadOutput(f"{model}'s reply was cut off ({finish_reason}).")
        if not content.strip() and not tool_calls:
            raise BadOutput(f"{model} sent an empty reply.")
        return ChatResult(content, tool_calls, finish_reason, cost)

    def _cost(self, model: str, tokens_in: float, tokens_out: float) -> float:
        price = self._live_prices().get(model, {})
        rates = price.get("input"), price.get("output")
        if (price.get("currency"), price.get("unit")) != ("INR", "per_1m_tokens") or not all(
                isinstance(rate, (int, float)) for rate in rates):
            raise SarvamError(f"No usable price found for {model}, so the call was not made.")
        return (tokens_in * rates[0] + tokens_out * rates[1]) / 1_000_000

    def _live_prices(self) -> dict[str, dict]:
        with self._asking_prices:
            if self._prices is None:
                try:
                    reply = self._http.get(f"{API}/models")
                    reply.raise_for_status()
                    self._prices = {m["id"]: m.get("pricing") or {} for m in reply.json()["data"]}
                except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
                    raise SarvamError("Could not get Sarvam's current prices, so no call was made.") from error
            return self._prices


def _text_tokens(value) -> float:
    """A high guess: three bytes a token, which also suits Hindi and other scripts."""
    if value is None:
        return 0.0
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return len(text.encode()) / 3

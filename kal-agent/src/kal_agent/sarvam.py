"""The only code that talks to Sarvam, and the spending limits on it.

Costs are in rupees before GST. When a cost is uncertain it is counted high,
so the real spend should never be more than the recorded one.
"""
import json
import logging
import math
import os
import random
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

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


class BudgetExceeded(Exception):
    pass


@dataclass(frozen=True)
class ChatResult:
    content: str
    tool_calls: list[dict]
    finish_reason: str
    cost: float


class Budget:
    """Limits for one run and for all runs together. Make a new one for each run."""

    _lock = threading.Lock()

    def __init__(self, ledger: Path, run_cap=25.0, total_cap=900.0, warn_at=500.0):
        self.ledger, self.run_cap, self.total_cap, self.warn_at = ledger, run_cap, total_cap, warn_at
        self.run_spent = 0.0

    @property
    def total_spent(self) -> float:
        """Read from disk every time, so two runs can't miss each other's spending."""
        try:
            total = float(json.loads(self.ledger.read_text())["total"])
        except FileNotFoundError:
            return 0.0
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise self._damaged() from error
        if not math.isfinite(total) or total < 0:
            raise self._damaged()
        return total

    @property
    def warning(self) -> bool:
        return self.total_spent >= self.warn_at

    def check(self, estimate: float) -> None:
        if self.run_spent + estimate > self.run_cap:
            raise BudgetExceeded(f"This run has reached its limit of ₹{self.run_cap:g}.")
        if self.total_spent + estimate > self.total_cap:
            raise BudgetExceeded(f"The project has reached its total limit of ₹{self.total_cap:g}.")

    def record(self, cost: float) -> None:
        with self._lock:
            self.run_spent += cost
            total = self.total_spent + cost
            self.ledger.parent.mkdir(parents=True, exist_ok=True)
            draft = self.ledger.with_suffix(".tmp")
            draft.write_text(json.dumps({"total": total}))
            os.replace(draft, self.ledger)
        if total >= self.warn_at:
            log.warning("Sarvam spending has reached ₹%.2f of ₹%g", total, self.total_cap)

    def _damaged(self) -> BudgetExceeded:
        return BudgetExceeded(f"The spending record can't be read, so calls are blocked: {self.ledger}")


class SarvamClient:
    def __init__(self, api_key: str, budget: Budget, transport=None, sleep=time.sleep):
        self.budget = budget
        self._sleep = sleep
        self._prices: dict[str, dict] | None = None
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
        return self._read(model, self._send(model, body, estimate), estimate)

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

    def _send(self, model: str, body: dict, estimate: float) -> httpx.Response:
        problem = ""
        for attempt in range(TRIES):
            self.budget.check(estimate)
            wait = random.uniform(0.5, 1) * 2 ** (attempt + 1)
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
                    return reply
                log.info("%s: HTTP %s on try %s", model, reply.status_code, attempt + 1)
                if reply.status_code not in _RETRY:
                    raise SarvamError(_STOP.get(
                        reply.status_code, f"Sarvam rejected the request (HTTP {reply.status_code})."))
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

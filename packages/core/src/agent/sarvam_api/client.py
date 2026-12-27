"""The only code that talks to Sarvam.

Costs are in rupees before GST. When a cost is uncertain it is counted high,
so the real spend should never be more than the recorded one.
"""
import base64
import json
import logging
import math
import random
import threading
import time
from dataclasses import dataclass

import httpx

from .budget import Budget

API = "https://api.sarvam.ai/v2"
SPEECH_API = "https://api.sarvam.ai"
# Speech isn't in the live price list. These are from the pricing page on 27 December 2026, pay as you go.
HEAR_MODEL, HEAR_PER_SECOND = "saaras:v4", 0.49 / 60
SPEAK_MODEL, SPEAK_PER_LETTER = "bulbul:v3", 3 / 1000
VOICE = "shubh"  # one of the voices that Sarvam lists for every language it speaks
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
        self._bearer = {"Authorization": f"Bearer {api_key}"}
        self._key = {"api-subscription-key": api_key}  # the header documented for embeddings and speech
        self._http = httpx.Client(timeout=120, transport=transport)

    def chat(self, model: str, messages: list[dict], *, max_tokens: int, tools=None,
             tool_choice=None, response_format=None, reasoning_effort=None) -> ChatResult:
        options = {"tools": tools, "tool_choice": tool_choice,
                   "response_format": response_format, "reasoning_effort": reasoning_effort}
        body = {"model": model, "messages": messages, "max_tokens": max_tokens,
                **{name: value for name, value in options.items() if value is not None}}
        estimate = self.estimate(model, messages, max_tokens=max_tokens, tools=tools,
                                 response_format=response_format)
        return _read_chat(model, *self._send(f"{API}/chat/completions", self._bearer, model, estimate, json=body))

    def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        """A vector for each text, in the same order."""
        body = {"model": model, "input": texts}
        estimate = self._cost(model, sum(map(_text_tokens, texts)), 0)
        data, _ = self._send(f"{API}/embeddings", self._key, model, estimate, json=body)
        try:
            found = {row["index"]: [float(n) for n in row["embedding"]] for row in data["data"]}
            vectors = [found[n] for n in range(len(texts))]
        except (KeyError, TypeError, ValueError):
            raise BadOutput(f"{model} sent a reply that can't be read.") from None
        if not all(vectors) or len({len(vector) for vector in vectors}) > 1:
            raise BadOutput(f"{model} sent a reply that can't be read.")
        return vectors

    def hear(self, wav: bytes, seconds: float) -> tuple[str, str]:
        """What is said in a recording of up to 30 seconds, and its language, such as "hi-IN"."""
        fields = {"model": HEAR_MODEL, "mode": "codemix",  # English words stay in English letters
                  "language_code": "unknown"}
        data, _ = self._send(f"{SPEECH_API}/speech-to-text", self._key, HEAR_MODEL,
                             math.ceil(seconds) * HEAR_PER_SECOND,
                             data=fields, files={"file": ("question.wav", wav, "audio/wav")})
        text, language = data.get("transcript"), data.get("language_code")
        if not isinstance(text, str):
            raise BadOutput(f"{HEAR_MODEL} sent a reply that can't be read.")
        return text, language if isinstance(language, str) else ""

    def speak(self, text: str, language: str) -> bytes:
        """The text read out, as a WAV file."""
        body = {"model": SPEAK_MODEL, "text": text, "language_code": language, "speaker": VOICE}
        data, _ = self._send(f"{SPEECH_API}/text-to-speech", self._key, SPEAK_MODEL, len(text) * SPEAK_PER_LETTER,
                             json=body)
        try:
            wav = base64.b64decode(data["audios"][0], validate=True)
        except (KeyError, IndexError, TypeError, ValueError):
            wav = b""
        if not wav.startswith(b"RIFF"):
            raise BadOutput(f"{SPEAK_MODEL} sent a reply that can't be read.")
        return wav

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

    def _send(self, url: str, headers: dict, model: str, estimate: float, **content) -> tuple[dict, float]:
        """The reply and its cost, which has been recorded."""
        problem = ""
        for attempt in range(TRIES):
            wait = random.uniform(0.5, 1) * 2 ** (attempt + 1)
            with self.budget.hold(estimate):  # not while waiting to try again
                try:
                    reply = self._http.post(url, headers=headers, **content)
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    problem = "Could not reach Sarvam. Check your internet connection."
                except httpx.TransportError:
                    # The call may have gone through and been charged.
                    self.budget.record(estimate)
                    problem = "Sarvam's reply did not arrive."
                else:
                    if reply.status_code == 200:
                        return self._count(model, reply, estimate)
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

    def _count(self, model: str, reply: httpx.Response, estimate: float) -> tuple[dict, float]:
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
        return data, cost

    def _cost(self, model: str, tokens_in: float, tokens_out: float) -> float:
        price = self._live_prices().get(model, {})
        rates = price.get("input"), price.get("output")
        if rates[1] is None and not tokens_out:  # embeddings are priced only by what is sent
            rates = rates[0], 0
        if (price.get("currency"), price.get("unit")) != ("INR", "per_1m_tokens") or not all(
                isinstance(rate, (int, float)) for rate in rates):
            raise SarvamError(f"No usable price found for {model}, so the call was not made.")
        return (tokens_in * rates[0] + tokens_out * rates[1]) / 1_000_000

    def _live_prices(self) -> dict[str, dict]:
        with self._asking_prices:
            if self._prices is None:
                try:
                    reply = self._http.get(f"{API}/models", headers=self._bearer)
                    reply.raise_for_status()
                    self._prices = {m["id"]: m.get("pricing") or {} for m in reply.json()["data"]}
                except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
                    raise SarvamError("Could not get Sarvam's current prices, so no call was made.") from error
            return self._prices


def _read_chat(model: str, data: dict, cost: float) -> ChatResult:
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


def _text_tokens(value) -> float:
    """A high guess: three bytes a token, which also suits Hindi and other scripts."""
    if value is None:
        return 0.0
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return len(text.encode()) / 3

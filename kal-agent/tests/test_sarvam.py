"""Every reply here is fake. No test contacts Sarvam or reads a real key."""
import json
import logging

import httpx
import pytest

from kal_agent.sarvam import BadOutput, Budget, BudgetExceeded, SarvamClient, SarvamError

MESSAGES = [{"role": "user", "content": "Hello"}]


def price(rate_in, rate_out, **extra):
    return {"currency": "INR", "unit": "per_1m_tokens", "input": rate_in, "output": rate_out, **extra}


def answer(content="ok", finish_reason="stop", tool_calls=None, tokens=(1000, 200)):
    message = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    body = {"choices": [{"finish_reason": finish_reason, "message": message}]}
    if tokens:
        body["usage"] = {"prompt_tokens": tokens[0], "completion_tokens": tokens[1]}
    return httpx.Response(200, json=body)


class FakeSarvam:
    """Hands out replies in order, repeating the last. A reply can be an exception."""

    def __init__(self, *replies, prices=None):
        self.replies = list(replies) or [answer()]
        self.prices = prices or {"gemma4": price(35, 90), "sarvam-105b": price(10, 25)}
        self.sent, self.slept = [], []

    def __call__(self, request):
        assert request.url.host == "api.sarvam.ai"
        if request.method == "GET":
            return httpx.Response(200, json={"data": [
                {"id": name, "pricing": pricing} for name, pricing in self.prices.items()]})
        self.sent.append(request)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, httpx.Response) else httpx.Response(reply, json={})


@pytest.fixture
def ledger(tmp_path):
    return tmp_path / "runs" / "spending.json"


@pytest.fixture
def connect(ledger):
    def make(fake, **limits):
        return SarvamClient("test-key", Budget(ledger, **limits),
                            transport=httpx.MockTransport(fake), sleep=fake.slept.append)
    return make


# Budget

def test_default_limits(ledger):
    budget = Budget(ledger)
    assert (budget.run_cap, budget.total_cap, budget.warn_at) == (25, 900, 500)


def test_total_survives_restart_and_run_starts_fresh(ledger):
    Budget(ledger).record(12.5)
    again = Budget(ledger)
    assert (again.total_spent, again.run_spent) == (12.5, 0)


def test_run_limit(ledger):
    budget = Budget(ledger)
    budget.record(24)
    budget.check(1)
    with pytest.raises(BudgetExceeded, match="run"):
        budget.check(1.01)


def test_total_limit_applies_across_runs(ledger):
    for _ in range(45):
        Budget(ledger).record(19.9)  # 895.5 in total
    with pytest.raises(BudgetExceeded, match="total"):
        Budget(ledger).check(5)


def test_two_open_budgets_share_the_total(ledger):
    first, second = Budget(ledger), Budget(ledger)
    first.record(10)
    second.record(5)
    assert first.total_spent == second.total_spent == 15


def test_warns_from_500(ledger):
    budget = Budget(ledger)
    budget.record(499)
    assert not budget.warning
    budget.record(1)
    assert budget.warning


@pytest.mark.parametrize("content", ["not json", "{}", '{"total": -5}', '{"total": "x"}', '{"total": NaN}'])
def test_damaged_record_stops_spending_instead_of_resetting(ledger, content):
    ledger.parent.mkdir()
    ledger.write_text(content)
    with pytest.raises(BudgetExceeded, match="record"):
        Budget(ledger).check(0.01)


# Cost and limits on real calls

def test_cost_uses_reported_tokens(connect):
    client = connect(FakeSarvam())
    assert client.chat("gemma4", MESSAGES, max_tokens=500).cost == pytest.approx(0.053)
    assert client.budget.total_spent == pytest.approx(0.053)


def test_uses_live_prices(connect):
    fake = FakeSarvam(prices={"sarvam-105b": price(29.28, 73.2)})
    assert connect(fake).chat("sarvam-105b", MESSAGES, max_tokens=500).cost == pytest.approx(0.04392)


@pytest.mark.parametrize("limits", [{"run_cap": 0.0001}, {"total_cap": 0.0001}])
def test_limit_blocks_before_sending(connect, limits):
    fake = FakeSarvam()
    with pytest.raises(BudgetExceeded):
        connect(fake, **limits).chat("gemma4", MESSAGES, max_tokens=500)
    assert fake.sent == []


def test_estimate_covers_images_tools_and_longest_reply(connect):
    client = connect(FakeSarvam())
    image = [{"role": "user", "content": [
        {"type": "text", "text": "x" * 300},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64," + "A" * 900_000}}]}]
    plain = client.estimate("gemma4", image, max_tokens=500)
    assert plain == pytest.approx((1300 * 35 + 500 * 90) / 1e6, rel=0.05)
    assert client.estimate("gemma4", image, max_tokens=500, tools=[{"x": "y" * 3000}]) > plain


def test_estimate_allows_for_hindi(connect):
    client = connect(FakeSarvam())
    hindi = [{"role": "user", "content": "कल" * 500}]
    assert client.estimate("gemma4", hindi, max_tokens=0) >= 1000 * 35 / 1e6


@pytest.mark.parametrize("prices", [
    {"other": price(1, 1)},
    {"gemma4": price(35, 90, currency="USD")},
    {"gemma4": price(35, 90, unit="per_token")},
    {"gemma4": price(None, 90)},
])
def test_unknown_price_blocks_the_call(connect, prices):
    fake = FakeSarvam(prices=prices)
    with pytest.raises(SarvamError, match="price"):
        connect(fake).chat("gemma4", MESSAGES, max_tokens=5)
    assert fake.sent == []


# Retries

def test_retries_429_and_503_then_succeeds(connect):
    fake = FakeSarvam(429, 503, answer())
    assert connect(fake).chat("gemma4", MESSAGES, max_tokens=50).content == "ok"
    assert len(fake.sent) == 3 and len(fake.slept) == 2 and fake.slept[1] > 0


def test_gives_up_after_three_tries(connect):
    fake = FakeSarvam(503)
    with pytest.raises(SarvamError, match="busy"):
        connect(fake).chat("gemma4", MESSAGES, max_tokens=50)
    assert len(fake.sent) == 3 and len(fake.slept) == 2


@pytest.mark.parametrize("status,words", [
    (400, "rejected"), (401, "key"), (402, "credits"), (403, "key"), (404, "rejected")])
def test_does_not_retry_what_cannot_succeed(connect, status, words):
    fake = FakeSarvam(status)
    with pytest.raises(SarvamError, match=words):
        connect(fake).chat("gemma4", MESSAGES, max_tokens=50)
    assert len(fake.sent) == 1


@pytest.mark.parametrize("header,wait", [("7", 7), ("9999", 30)])
def test_waits_as_long_as_sarvam_asks_up_to_30_seconds(connect, header, wait):
    fake = FakeSarvam(httpx.Response(429, headers={"Retry-After": header}, json={}), answer())
    connect(fake).chat("gemma4", MESSAGES, max_tokens=50)
    assert fake.slept == [wait]


def test_lost_reply_counts_as_spent(connect):
    """Sarvam may have charged for a call even though its reply never arrived."""
    client = connect(FakeSarvam(httpx.ReadTimeout("slow"), answer()))
    client.chat("gemma4", MESSAGES, max_tokens=500)
    assert client.budget.total_spent == pytest.approx(
        0.053 + client.estimate("gemma4", MESSAGES, max_tokens=500))


@pytest.mark.parametrize("status,counted", [(429, False), (503, False), (500, True), (502, True), (504, True)])
def test_server_errors_that_may_be_charged_are_counted(connect, status, counted):
    client = connect(FakeSarvam(status, answer()))
    client.chat("gemma4", MESSAGES, max_tokens=500)
    extra = client.estimate("gemma4", MESSAGES, max_tokens=500) if counted else 0
    assert client.budget.total_spent == pytest.approx(0.053 + extra)


def test_limit_is_checked_again_before_each_retry(connect):
    fake = FakeSarvam(httpx.ReadTimeout("slow"))
    with pytest.raises(BudgetExceeded):
        connect(fake, run_cap=0.05).chat("gemma4", MESSAGES, max_tokens=500)
    assert len(fake.sent) == 1


def test_no_connection(connect):
    client = connect(FakeSarvam(httpx.ConnectError("offline")))
    with pytest.raises(SarvamError, match="reach"):
        client.chat("gemma4", MESSAGES, max_tokens=50)
    assert client.budget.total_spent == 0


# Replies

def test_returns_tool_calls(connect):
    call = {"id": "1", "type": "function", "function": {"name": "web_search", "arguments": "{}"}}
    result = connect(FakeSarvam(answer(None, "tool_calls", [call]))).chat("sarvam-105b", MESSAGES, max_tokens=50)
    assert result.tool_calls == [call] and result.content == ""


@pytest.mark.parametrize("reply", [
    answer("", "length"), answer("half an ans", "length"), answer(""), answer(None),
    answer("x", "content_filter"),
    httpx.Response(200, text="not json"), httpx.Response(200, json={"choices": []}),
])
def test_empty_cut_off_or_broken_output_is_an_error_but_still_counted(connect, reply):
    client = connect(FakeSarvam(reply))
    with pytest.raises(BadOutput):
        client.chat("gemma4", MESSAGES, max_tokens=500)
    assert client.budget.total_spent > 0


def test_missing_usage_is_counted_at_the_estimate(connect):
    client = connect(FakeSarvam(answer(tokens=None)))
    cost = client.chat("gemma4", MESSAGES, max_tokens=500).cost
    assert cost == client.estimate("gemma4", MESSAGES, max_tokens=500) > 0


def test_sends_only_the_options_given(connect):
    fake = FakeSarvam()
    client = connect(fake)
    client.chat("gemma4", MESSAGES, max_tokens=50)
    client.chat("sarvam-105b", MESSAGES, max_tokens=60, reasoning_effort="low", tools=[{"a": 1}])
    first, second = (json.loads(request.content) for request in fake.sent)
    assert first == {"model": "gemma4", "messages": MESSAGES, "max_tokens": 50}
    assert second["reasoning_effort"] == "low" and second["tools"] == [{"a": 1}]
    assert fake.sent[0].headers["authorization"] == "Bearer test-key"


def test_logs_and_errors_hold_no_content_or_key(connect, caplog, ledger):
    caplog.set_level(logging.DEBUG)
    secret = [{"role": "user", "content": "CANARY-TEXT"}]
    connect(FakeSarvam(answer("CANARY-REPLY"))).chat("gemma4", secret, max_tokens=50)
    echo = httpx.Response(400, json={"error": {"message": "bad: CANARY-TEXT test-key"}})
    with pytest.raises(SarvamError) as error:
        connect(FakeSarvam(echo)).chat("gemma4", secret, max_tokens=50)
    for text in (caplog.text, str(error.value), ledger.read_text()):
        assert "CANARY" not in text and "test-key" not in text
    assert "gemma4" in caplog.text

import threading

import pytest

from agent.sarvam_api.budget import Budget, BudgetExceeded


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


# Several calls at once

def test_calls_at_once_cannot_pass_the_limit_together(ledger):
    """Each would fit alone. The second waits for the first, then is refused, because the money is gone."""
    budget, refused = Budget(ledger, run_cap=10), []

    def second():
        try:
            with budget.hold(6):
                pass
        except BudgetExceeded as error:
            refused.append(error)

    with budget.hold(6):
        other = threading.Thread(target=second)
        other.start()
        other.join(0.1)
        assert other.is_alive() and not refused
        budget.record(6)
    other.join(5)
    assert len(refused) == 1


def test_a_call_that_cost_less_leaves_room_for_the_waiting_one(ledger):
    budget, went = Budget(ledger, run_cap=10), threading.Event()

    def second():
        with budget.hold(6):
            went.set()

    with budget.hold(6):
        threading.Thread(target=second).start()
        assert not went.wait(0.1)
        budget.record(1)
    assert went.wait(5)


def test_total_limit_counts_calls_from_another_run(ledger):
    first, second = Budget(ledger, total_cap=10), Budget(ledger, total_cap=10)
    went = threading.Event()

    def later():
        with second.hold(6):
            went.set()

    with first.hold(6):
        threading.Thread(target=later).start()
        assert not went.wait(0.1)
    assert went.wait(5)


def test_a_failed_call_gives_its_money_back(ledger):
    budget = Budget(ledger, run_cap=10)
    with pytest.raises(RuntimeError), budget.hold(9):
        raise RuntimeError
    with budget.hold(9):
        pass


def test_nothing_is_lost_when_many_record_at_once(ledger):
    budget = Budget(ledger)
    threads = [threading.Thread(target=budget.record, args=(1,)) for _ in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert budget.run_spent == budget.total_spent == 20

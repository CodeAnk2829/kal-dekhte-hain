import pytest

from kal_agent.sarvam_api.budget import Budget, BudgetExceeded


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

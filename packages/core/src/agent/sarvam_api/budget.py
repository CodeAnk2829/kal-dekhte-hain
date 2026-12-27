"""Spending limits on Sarvam, for one run and for all runs together.

Costs are in rupees before GST.
"""
import json
import logging
import math
import os
import threading
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

log = logging.getLogger(__name__)


class BudgetExceeded(Exception):
    pass


class Budget:
    """Limits for one run and for all runs together. Make a new one for each run."""

    _lock = threading.Condition()  # shared by all runs. Told whenever a held amount is given back.
    _held_in_all: dict[Path, float] = defaultdict(float)

    def __init__(self, ledger: Path, run_cap=25.0, total_cap=900.0, warn_at=500.0):
        self.ledger, self.run_cap, self.total_cap, self.warn_at = ledger, run_cap, total_cap, warn_at
        self.run_spent = self._held = 0.0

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
            raise BudgetExceeded(f"This run or chat has reached its limit of ₹{self.run_cap:g}. Start a new one to go on.")
        if self.total_spent + estimate > self.total_cap:
            raise BudgetExceeded(f"The project has reached its total limit of ₹{self.total_cap:g}.")

    @contextmanager
    def hold(self, estimate: float):
        """Sets money aside for one call, so that calls at the same time can't pass a limit together.

        Waits while other calls hold the money, because most cost less than their estimate.
        """
        with self._lock:
            self.check(estimate)
            while not self._fits(estimate):
                self._lock.wait()
                self.check(estimate)
            self._hold(estimate)
        try:
            yield
        finally:
            with self._lock:
                self._hold(-estimate)
                self._lock.notify_all()

    def _fits(self, estimate: float) -> bool:
        if not self._held_in_all[self.ledger]:
            return True
        return (self.run_spent + self._held + estimate <= self.run_cap
                and self.total_spent + self._held_in_all[self.ledger] + estimate <= self.total_cap)

    def _hold(self, amount: float) -> None:
        # rounded, so that adding and taking away leaves exactly zero
        self._held = round(self._held + amount, 9)
        self._held_in_all[self.ledger] = round(self._held_in_all[self.ledger] + amount, 9)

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

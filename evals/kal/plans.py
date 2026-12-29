"""Asks Kal 14 questions about resources, study times and what posts say, in two chats.

    uv run python -m evals.kal.plans          shows the cost, sends nothing
    uv run python -m evals.kal.plans --yes    runs it, using Sarvam credits
"""
import argparse
import json
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time
from pathlib import Path

from agent.library.kal import KAL_MODEL, Chat
from agent.library.store import Library, StudyTime
from agent.models import Resource
from agent.sarvam_api.budget import Budget, BudgetExceeded
from agent.sarvam_api.client import SarvamClient, SarvamError
from evals.kal.grader import FOLDER, TODAY, Case, fill, right_language
from evals.kal.languages import Notes
from evals.paths import RUNS
from local_app.platforms.macos.keychain import get_key

MOST_RUPEES = 3.0  # the budget refuses any call that could pass this
CHECKS = ("right posts", "right details", "right facts in the answer", "right language")


def load() -> dict:
    return json.loads((FOLDER / "plans.json").read_text())


def fill_plans(library: Library) -> None:
    fill(library)
    for plan in load()["plans"]:
        library.set_plan(plan["ids"], plan["goal"], [Resource(*one) for one in plan["resources"]])
        days = [datetime.fromisoformat(day) for day in plan["days"]]
        library.set_times(plan["ids"], "made-up", [StudyTime(d.replace(hour=19), d.replace(hour=20)) for d in days])


def main(argv=None, client=None) -> None:
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("--yes", action="store_true", help="spend credits")
    args = options.parse_args(argv)
    cases = load()["questions"]
    print(f"{len(cases)} questions with {KAL_MODEL}: at most ₹{MOST_RUPEES:.2f} before GST.")
    if not args.yes:
        print("Nothing was sent. Add --yes to run it.")
        return
    client = client or SarvamClient(get_key("sarvam"), Budget(RUNS / "spending.json", run_cap=MOST_RUPEES))
    half = len(cases) // 2
    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(lambda some: _chat(client, some), (cases[:half], cases[half:]))
    results = first + second
    for result in results:
        wrong = [check for check in CHECKS if not result["checks"][check]]
        print(f"\n{'WRONG: ' + ', '.join(wrong) if wrong else 'ok'}\n  {result['question']}\n  {result['message']}\n"
              f"  shown {result['shown']}, right {result['right']}, details {result['details']}")
    print()
    for check in CHECKS:
        print(f"{check}: {sum(result['checks'][check] for result in results)}/{len(results)}")
    print(f"Cost ₹{client.budget.run_spent:.2f}, project total ₹{client.budget.total_spent:.2f}, before GST")
    path = RUNS / "kal-plans" / f"{datetime.now():%Y%m%d-%H%M%S-%f}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    print(f"Saved to {path}")


def _chat(client, cases: list[dict]) -> list[dict]:
    with tempfile.TemporaryDirectory() as folder:
        library, notes = Library(Path(folder) / "library.db"), Notes(client)
        fill_plans(library)
        chat = Chat(library, lambda: notes, lambda: datetime.combine(TODAY, time(12)))
        return [_ask(chat, notes, case) for case in cases]


def _ask(chat: Chat, notes: Notes, case: dict) -> dict:
    notes.replies = []
    try:
        turn = chat.ask(case["question"])
        message, shown, details = turn.message, turn.ids, list(turn.wanted.about)
        checks = check(case, message, shown, details)
    except (SarvamError, BudgetExceeded) as error:
        message, shown, details, checks = f"No answer: {error}", [], [], dict.fromkeys(CHECKS, False)
    return {**case, "message": message, "shown": shown, "details": details, "checks": checks, "replies": notes.replies}


def check(case: dict, message: str, shown: list[str], details: list[str]) -> dict[str, bool]:
    """Extra details are fine, missing ones aren't. The facts are judged by words the answer has to contain."""
    return dict(zip(CHECKS, (
        set(case["right"]) <= set(shown) <= {*case["right"], *case.get("fine", [])}, set(case["about"]) <= set(details),
        all(re.search(words, message) for words in case["says"]),
        right_language(Case(case["language"], case["question"], []), message))))


if __name__ == "__main__":
    main()

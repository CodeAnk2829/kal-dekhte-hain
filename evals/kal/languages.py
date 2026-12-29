"""Asks Kal 14 questions in two chats that change language every time, and checks the language of the answers.

    uv run python -m evals.kal.languages          shows the cost, sends nothing
    uv run python -m evals.kal.languages --yes    runs it, using Sarvam credits
"""
import argparse
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time
from pathlib import Path

from agent.library.kal import KAL_MODEL, NUMBERED, Chat
from agent.library.store import Library
from agent.sarvam_api.budget import Budget, BudgetExceeded
from agent.sarvam_api.client import SarvamClient, SarvamError
from evals.kal.grader import FOLDER, TODAY, Case, fill, right_language, share
from evals.paths import RUNS
from local_app.platforms.macos.keychain import get_key

MOST_RUPEES = 3.0  # the budget refuses any call that could pass this


class Notes:
    """The client, keeping what the model answered, so that a mistake can be traced."""

    def __init__(self, client):
        self._client, self.replies, self.rewrites = client, [], 0

    def chat(self, *args, tools=None, **options):
        self.rewrites += not tools  # only a rewrite is asked for without them
        reply = self._client.chat(*args, tools=tools, **options)
        self.replies.append(reply.tool_calls or reply.content)
        return reply

    def embed(self, *args):
        return self._client.embed(*args)


def main(argv=None, client=None) -> None:
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("--yes", action="store_true", help="spend credits")
    args = options.parse_args(argv)
    cases = json.loads((FOLDER / "languages.json").read_text())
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
        print(f"\n{'ok   ' if result['right_language'] else 'WRONG'} {result['language']}: {result['question']}\n      "
              f"{result['message']}{'  (rewritten)' if result['rewritten'] else ''}\n      shown {result['shown']}, right {result['right']}")
    found = [share(result["right"], result["shown"]) for result in results]
    print(f"\nright language: {sum(result['right_language'] for result in results)}/{len(results)}")
    print(f"right screenshots shown: {sum(n for n, _ in found)}/{sum(n for _, n in found)}")
    print(f"rewritten: {sum(result['rewritten'] for result in results)}, "
          f"still with numbers: {sum(bool(NUMBERED.search(result['message'])) for result in results)}")
    print(f"Cost ₹{client.budget.run_spent:.2f}, project total ₹{client.budget.total_spent:.2f}, before GST")
    path = RUNS / "kal-languages" / f"{datetime.now():%Y%m%d-%H%M%S-%f}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    print(f"Saved to {path}")


def _chat(client, cases: list[dict]) -> list[dict]:
    with tempfile.TemporaryDirectory() as folder:
        library, notes = Library(Path(folder) / "library.db"), Notes(client)
        fill(library)
        chat = Chat(library, lambda: notes, lambda: datetime.combine(TODAY, time(12)))
        return [_ask(chat, notes, case) for case in cases]


def _ask(chat: Chat, notes: Notes, case: dict) -> dict:
    notes.replies, notes.rewrites = [], 0
    try:
        turn = chat.ask(case["question"], case["heard"])
        message, shown = turn.message, turn.ids
        right = right_language(Case(case["language"], case["question"], []), message)
    except (SarvamError, BudgetExceeded) as error:
        message, shown, right = f"No answer: {error}", [], False
    return {**case, "message": message, "shown": shown, "right_language": right,
            "rewritten": notes.rewrites > 0, "replies": notes.replies}


if __name__ == "__main__":
    main()

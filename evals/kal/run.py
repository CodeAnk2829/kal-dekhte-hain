"""Asks Kal 40 questions about a made-up library, and compares searching by word, by meaning and both.

    uv run python -m evals.kal.run          shows the cost, sends nothing
    uv run python -m evals.kal.run --yes    runs it, using Sarvam credits
"""
import argparse
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time
from pathlib import Path

from agent.library.kal import CANNOT, EMBED_MODEL, FIND, KAL_MODEL, MAX_TOKENS, PROMPT, TRIES, answer
from agent.library.search import MOST
from agent.library.store import Library, document
from agent.sarvam_api.budget import Budget, BudgetExceeded
from agent.sarvam_api.client import SarvamClient, SarvamError
from evals.kal.grader import TARGETS, TODAY, fill, grade, load_cases, right_language, share, ways
from evals.paths import RUNS
from local_app.platforms.macos.keychain import get_key

MOST_RUPEES = 22.5
AT_ONCE = 3


class Notes:
    """The client, keeping what the model answered for one question."""

    def __init__(self, client):
        self._client, self.replies = client, []

    def chat(self, *args, **options):
        reply = self._client.chat(*args, **options)
        self.replies.append(reply.tool_calls)
        return reply

    def embed(self, *args):
        return self._client.embed(*args)


def main(argv=None, client=None) -> None:
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("--yes", action="store_true", help="spend credits")
    args = options.parse_args(argv)
    cases = load_cases()
    client = client or SarvamClient(get_key("sarvam"), Budget(RUNS / "spending.json", run_cap=MOST_RUPEES))
    with tempfile.TemporaryDirectory() as folder:
        library = Library(Path(folder) / "library.db")
        fill(library)
        questions = len(cases) + sum(bool(case.after) for case in cases)
        print(f"{questions} questions with {KAL_MODEL} and {EMBED_MODEL}, about {library.count()} made-up "
              f"screenshots: at most ₹{_most(client, library, questions):.2f} before GST.")
        if not args.yes:
            print("Nothing was sent. Add --yes to run it.")
            return
        answers = _ask_all(client, library, cases)
    _mistakes(cases, answers)
    results = {}
    for name, group in (("questions used before", [case for case in cases if not case.new]),
                        ("new questions", [case for case in cases if case.new])):
        print(f"\n{len(group)} {name}")
        results[name] = _report(group, answers)
    print(f"Cost ₹{client.budget.run_spent:.2f}, project total ₹{client.budget.total_spent:.2f}, before GST")
    path = RUNS / "kal" / f"{datetime.now():%Y%m%d-%H%M%S-%f}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"model": KAL_MODEL, "cost": client.budget.run_spent, "results": results, "answers": answers}, ensure_ascii=False, indent=2))
    print(f"Saved to {path}")


def _most(client, library: Library, questions: int) -> float:
    """If every reply is as long as allowed, every one has to be asked for twice, and so does a translation."""
    dearest = "x" * (len(PROMPT) + MOST * 700 + 2000)  # the matches and the earlier question
    call = client.estimate(KAL_MODEL, [{"role": "user", "content": dearest}], max_tokens=MAX_TOKENS,
                           tools=[FIND, CANNOT])
    translation = client.estimate(KAL_MODEL, [{"role": "user", "content": "x" * 3000}], max_tokens=MAX_TOKENS)
    texts = [document(shot.result) for shot in library.all()] + ["x" * 400] * questions
    embedding = client.estimate(EMBED_MODEL, [{"content": text} for text in texts], max_tokens=0)
    return questions * TRIES * (2 * call + translation) + embedding


def _ask_all(client, library: Library, cases) -> dict[str, dict]:
    # The first question also embeds the screenshots, so it goes alone.
    with ThreadPoolExecutor(AT_ONCE) as pool:
        given = [_ask_one(client, library, cases[0]), *pool.map(lambda case: _ask_one(client, library, case), cases[1:])]
    return {case.question: answer for case, answer in zip(cases, given) if answer}


def _ask_one(client, library: Library, case) -> dict | None:
    searched, notes = [], Notes(client)

    def ask(question, earlier):
        return answer(notes, library, question, earlier, datetime.combine(TODAY, time(12)), lambda *seen: searched.append(seen))

    try:
        earlier = [ask(case.after, [])] if case.after else []
        searched.clear()
        turn = ask(case.question, earlier)
    except (SarvamError, BudgetExceeded) as error:
        print(f"No answer to {case.question!r}: {error}")
        return None
    wanted, vector = searched[-1] if searched else (None, None)
    return {"message": turn.message, "shown": turn.ids, "words_only": turn.words_only, "searched": str(wanted),
            "ways": ways(library.all(), wanted, vector) if wanted else {}, "replies": notes.replies}


def _mistakes(cases, answers) -> None:
    for case in cases:
        if not (given := answers.get(case.question)):
            continue
        missed = [i for i in case.right if i not in given["shown"]]
        extra = [i for i in given["shown"] if i not in {*case.right, *case.fine}]
        if missed or extra or not right_language(case, given["message"]):
            print(f"  {case.question}\n    missed {missed or 'none'}, extra {extra or 'none'}: {given['message']}")
    if any(given["words_only"] for given in answers.values()):
        print("Searching by meaning failed for some questions, so the comparison isn't fair.")


def _report(cases, answers) -> dict[str, tuple[int, int]]:
    scores = grade(cases, answers)
    for name, target in TARGETS.items():
        right, total = scores[name]
        print(f"  {name:<26} {right}/{total}  (target {target:.0%})")
    passed = all(total and right / total >= TARGETS[name] for name, (right, total) in scores.items())
    for way in ("word", "meaning", "both"):
        pairs = [share(case.right, answers.get(case.question, {}).get("ways", {}).get(way, [])) for case in cases]
        scores[way] = sum(right for right, _ in pairs), sum(total for _, total in pairs)
        print(f"  among the matches by {way:<8} {scores[way][0]}/{scores[way][1]}")
    print("  PASSED" if passed else "  NOT YET")
    return scores


if __name__ == "__main__":
    main()

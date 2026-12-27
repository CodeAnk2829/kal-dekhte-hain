"""Has Sarvam speak six questions and turn them back into text, to check both speech models.

    uv run python -m evals.voice.run          shows the cost, sends nothing
    uv run python -m evals.voice.run --yes    runs it, using Sarvam credits

It is a computer voice without any noise, so real speech will be harder to understand.
"""
import argparse
import json
import subprocess
import tempfile
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from agent.library.kal import MAX_QUESTION
from agent.library.voice import RATE, hear
from agent.sarvam_api.budget import Budget, BudgetExceeded
from agent.sarvam_api.client import HEAR_MODEL, SPEAK_MODEL, SarvamClient, SarvamError
from evals.paths import CASES, RUNS
from local_app.platforms.macos.keychain import get_key

MOST_RUPEES = 2.0  # the budget refuses any call that could pass this
AT_ONCE = 3


def main(argv=None, client=None, convert=None) -> None:
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("--yes", action="store_true", help="spend credits")
    args = options.parse_args(argv)
    cases = json.loads((CASES / "voice" / "questions.json").read_text())
    print(f"{len(cases)} questions with {SPEAK_MODEL} and {HEAR_MODEL}: at most ₹{MOST_RUPEES:.2f} before GST.")
    if not args.yes:
        print("Nothing was sent. Add --yes to run it.")
        return
    client = client or SarvamClient(get_key("sarvam"), Budget(RUNS / "spending.json", run_cap=MOST_RUPEES))
    folder = RUNS / "voice" / f"{datetime.now():%Y%m%d-%H%M%S-%f}"
    folder.mkdir(parents=True)
    with ThreadPoolExecutor(AT_ONCE) as pool:
        results = list(pool.map(lambda case: _try(client, case, folder, convert or at_our_rate), cases))
    for result in results:
        print(f"\n{result['language']}  asked  {result['question']}")
        print(f"       heard  {result['heard'] or result['problem']}  ({result['heard_language'] or 'no language'})")
    for name in ("right_language", "right_words"):
        print(f"\n{name.replace('_', ' ')}: {sum(result[name] for result in results)}/{len(results)}", end="")
    print(f"\nCost ₹{client.budget.run_spent:.2f}, project total ₹{client.budget.total_spent:.2f}, before GST")
    (folder / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
    print(f"Saved to {folder}")


def _try(client, case: dict, folder: Path, convert) -> dict:
    heard = language = problem = ""
    try:
        sound = client.speak(case["question"], case["language"])
        (folder / f"{case['language']}.wav").write_bytes(sound)
        heard, language = hear(client, convert(sound), MAX_QUESTION)
    except (SarvamError, BudgetExceeded) as error:
        problem = str(error)
    return {**case, "heard": heard, "heard_language": language, "problem": problem,
            "right_language": language == case["language"], "right_words": has_words(heard, case["words"])}


def has_words(heard: str, words: list[list[str]]) -> bool:
    """Each word has to be there, in one of its spellings."""
    text = _plain(heard)
    return all(any(_plain(spelling) in text for spelling in spellings) for spellings in words)


def _plain(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def at_our_rate(sound: bytes) -> bytes:
    """The same recording in the form that the page sends."""
    with tempfile.TemporaryDirectory() as folder:
        before, after = Path(folder) / "before.wav", Path(folder) / "after.wav"
        before.write_bytes(sound)
        subprocess.run(["afconvert", "-f", "WAVE", "-d", f"LEI16@{RATE}", "-c", "1", before, after], check=True)
        return after.read_bytes()


if __name__ == "__main__":
    main()

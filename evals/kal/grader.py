"""Scores Kal's answers, and how well each way of searching found the right screenshots."""
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from agent.library.search import MOST, Wanted, search, split_words
from agent.library.store import Library, SavedShot
from agent.models import NOT_STUDY, ReadResult
from evals.paths import CASES

FOLDER = CASES / "kal"
TODAY = date(2026, 12, 27)  # the questions say "yesterday"
TARGETS = {"found": 0.9, "nothing extra": 0.9, "nothing found, when right": 0.8, "right language": 0.95}
ALPHABETS = {"Hindi": r"[\u0900-\u097f]", "Marathi": r"[\u0900-\u097f]", "Telugu": r"[\u0c00-\u0c7f]",
             "Bengali": r"[\u0980-\u09ff]", "Tamil": r"[\u0b80-\u0bff]"}
HINDI = frozenset(  # common Hindi words in English letters. Kal checks itself with a list of its own.
    "aap aapka aapke aapki aapko aapne aur bhi ek hai hain hoon iska jo ka kaise kaun ke ki kiya ko koi kya liye maine mein "
    "mila mile mili mujhe nahi nahin raha rahe se toh wala wale wali woh yeh".split())


@dataclass(frozen=True)
class Case:
    language: str
    question: str
    right: list[str]  # should be shown
    fine: list[str] = field(default_factory=list)  # may be shown
    after: str = ""  # a question asked just before
    new: bool = False  # kept aside: written before the last change to Kal, and not used to make it


def load_cases() -> list[Case]:
    return [Case(**row) for row in json.loads((FOLDER / "questions.json").read_text())]


def fill(library: Library) -> None:
    for row in json.loads((FOLDER / "library.json").read_text()):
        result = ReadResult(row["id"], row["genre"] != NOT_STUDY, row["genre"], row["topic"], row["summary"],
                            row["author"], 1.0)
        library.add(result, datetime.fromisoformat(row["saved"]), row["text"], b"")


def ways(shots: list[SavedShot], wanted: Wanted, vector) -> dict[str, list[str]]:
    """What each way of searching puts among the matches."""
    by_word = Wanted("", wanted.words or wanted.meaning.split(), wanted.genre, wanted.since, wanted.until)
    only_words = search(shots, by_word, None)[0] if by_word.words or not wanted.meaning else []
    by_meaning = Wanted(wanted.meaning, [], wanted.genre, wanted.since, wanted.until)
    found = {"word": only_words, "meaning": search(shots, by_meaning, vector)[0],
             "both": search(shots, wanted, vector)[0]}
    return {way: [match.shot.result.image_id for match in matches[:MOST]] for way, matches in found.items()}


def share(wanted: list[str], got: list[str]) -> tuple[int, int]:
    return len(set(wanted) & set(got)), len(wanted)


def right_language(case: Case, message: str) -> bool:
    """Judged by the alphabet and, in English letters, by common Hindi words."""
    if pattern := ALPHABETS.get(case.language):
        return bool(re.search(pattern, message))
    if any(re.search(pattern, message) for pattern in ALPHABETS.values()):
        return False
    return (len(HINDI & set(split_words(message))) >= 2) == (case.language == "Hinglish")


def grade(cases: list[Case], answers: dict[str, dict]) -> dict[str, tuple[int, int]]:
    """right, total for each target. A question without an answer counts as wrong."""
    scores = {name: [0, 0] for name in TARGETS}

    def count(name: str, right: int, total: int) -> None:
        scores[name][0] += right
        scores[name][1] += total

    for case in cases:
        answer = answers.get(case.question)
        shown = answer["shown"] if answer else []
        if case.right:
            count("found", *share(case.right, shown))
            count("nothing extra", len(set(shown) & {*case.right, *case.fine}), len(shown))
        else:
            count("nothing found, when right", bool(answer) and set(shown) <= set(case.fine), 1)
        count("right language", bool(answer) and right_language(case, answer["message"]), 1)
    return {name: (right, total) for name, (right, total) in scores.items()}

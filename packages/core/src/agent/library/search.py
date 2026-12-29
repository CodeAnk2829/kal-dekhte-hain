"""Finds saved screenshots in two ways at once: by meaning and by exact word. Nothing here uses the network."""
import math
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime

from ..sarvam_api.replies import JOINERS
from .store import SavedShot, StudyTime

MOST = 10
BEGINNING = 4  # a word this long also matches longer ones that start with it, such as "index" and "indexes"
IN_PICTURE = 0.5  # a word found only in the image's own text counts for less, because menus and adverts are in it too
CLOSE = 0.4  # how far from an average screenshot (0) to the closest one (1) a match by meaning must be
ABOUT = ("resources", "study_times", "what_it_says", "goal")
EVEN_OUT = 60  # the usual value for joining ranked lists: being near the top of both beats being first in one


@dataclass(frozen=True)
class Wanted:
    meaning: str = ""
    words: list[str] = field(default_factory=list)
    genre: str = ""
    since: date | None = None
    until: date | None = None
    study_since: date | None = None  # when it is studied, not when it was saved
    study_until: date | None = None
    in_calendar: bool | None = None
    about: tuple[str, ...] = ()  # what they want to know, from ABOUT

    @property
    def has_topic(self) -> bool:
        return bool(self.meaning or self.words)

    @property
    def is_about_study(self) -> bool:
        return bool(self.study_since or self.study_until or self.in_calendar is not None)


@dataclass(frozen=True)
class Match:
    shot: SavedShot
    words: list[str]  # the wanted words it contains


def search(shots: Sequence[SavedShot], wanted: Wanted, vector: Sequence[float] | None = None) -> tuple[list[Match], int]:
    """The best matches, and how many screenshots fit the dates and category.

    Whether something is studied only moves it up when a topic is given too. For "is hashing on Friday?"
    the post about hashing has to be found even if it is on Monday.
    """
    dated = [shot for shot in shots if (not wanted.since or shot.saved.date() >= wanted.since)
             and (not wanted.until or shot.saved.date() <= wanted.until)]
    fitting = [shot for shot in dated if not wanted.genre or shot.result.genre == wanted.genre]
    if not wanted.has_topic:
        if wanted.is_about_study:
            fitting = [shot for shot in fitting if is_studied(shot, wanted)]
            fitting.sort(key=lambda shot: min((time.start for time in times_wanted(shot, wanted)), default=datetime.max))
            fitting = _topics_first(fitting)
        return [Match(shot, []) for shot in fitting[:MOST]], len(fitting)
    found = _by_word(dated, wanted.words)
    # The category may be a wrong guess, so it moves its screenshots up without leaving the others out.
    ranks = [[n for n, _ in sorted(found.items(), key=lambda item: -item[1][0])],
             _by_meaning(dated, vector, all_of_them=bool(wanted.since or wanted.until)),
             [n for n, shot in enumerate(dated) if shot.result.genre == wanted.genre],
             [n for n, shot in enumerate(dated) if wanted.is_about_study and is_studied(shot, wanted)]]
    scores: Counter[int] = Counter()
    for order in ranks:
        for place, n in enumerate(order[:MOST * 2]):
            scores[n] += 1 / (EVEN_OUT + place)
    return [Match(dated[n], found[n][1] if n in found else []) for n, _ in scores.most_common(MOST)], len(fitting)


def _topics_first(shots: list[SavedShot]) -> list[SavedShot]:
    """One post of every topic before a second post of any, so that a busy week isn't cut short by repeats."""
    seen: Counter[str] = Counter()
    rounds: list[tuple[int, SavedShot]] = []
    for shot in shots:
        topic = shot.result.topic.casefold()
        rounds.append((seen[topic], shot))
        seen[topic] += 1
    return [shot for _, shot in sorted(rounds, key=lambda pair: pair[0])]


def is_studied(shot: SavedShot, wanted: Wanted) -> bool:
    """Whether it is in the calendar on the wanted days. Only a post worth studying counts as missing from it."""
    if wanted.study_since or wanted.study_until:
        return bool(times_wanted(shot, wanted))
    return bool(shot.times) if wanted.in_calendar else shot.result.is_study and not shot.times


def times_wanted(shot: SavedShot, wanted: Wanted) -> list[StudyTime]:
    """What is in the calendar for it on the wanted days."""
    return [time for time in shot.times if (not wanted.study_since or time.start.date() >= wanted.study_since)
            and (not wanted.study_until or time.start.date() <= wanted.study_until)]


def split_words(text: str) -> list[str]:
    """Lower-case words. Vowel signs belong to the word, which Python's own \\w gets wrong for Hindi."""
    text = unicodedata.normalize("NFKC", text).casefold()
    return "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text if c not in JOINERS).split()


def _by_meaning(shots: Sequence[SavedShot], vector: Sequence[float] | None, all_of_them: bool) -> list[int]:
    """Closest first. Something is always closest, so weak matches are left out unless the dates chose already."""
    if not vector:
        return []
    close = {n: math.sumprod(vector, shot.vector) for n, shot in enumerate(shots)
             if shot.vector and len(shot.vector) == len(vector)}
    if close and not all_of_them:
        average = sum(close.values()) / len(close)
        least = average + CLOSE * (max(close.values()) - average)
        close = {n: score for n, score in close.items() if score >= least}
    return sorted(close, key=lambda n: -close[n])


def _by_word(shots: Sequence[SavedShot], wanted: Sequence[str]) -> dict[int, tuple[float, list[str]]]:
    """The screenshots with any of the words: a score and the words found. A rare word counts for more."""
    words = list(dict.fromkeys(word for text in wanted for word in split_words(text)))
    if not words:
        return {}
    described, pictured = [], []
    for shot in shots:
        r = shot.result
        described.append(set(split_words(f"{r.topic} {r.summary} {r.visible_source or ''}")))
        pictured.append(set(split_words(shot.text)))
    scores: dict[int, float] = {}
    found: dict[int, list[str]] = {}
    for word in words:
        weights = {n: 1 if _has(described[n], word) else IN_PICTURE for n in range(len(shots))
                   if _has(described[n], word) or _has(pictured[n], word)}
        rare = math.log(1 + len(shots) / len(weights)) if weights else 0
        for n, weight in weights.items():
            scores[n] = scores.get(n, 0) + rare * weight
            found.setdefault(n, []).append(word)
    return {n: (scores[n], found[n]) for n in scores}


def _has(words: set[str], wanted: str) -> bool:
    return wanted in words or len(wanted) >= BEGINNING and any(word.startswith(wanted) for word in words)

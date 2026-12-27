"""Finds saved screenshots in two ways at once: by meaning and by exact word. Nothing here uses the network."""
import math
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

from ..sarvam_api.replies import JOINERS
from .store import SavedShot

MOST = 10
BEGINNING = 4  # a word this long also matches longer ones that start with it, such as "index" and "indexes"
IN_PICTURE = 0.5  # a word found only in the image's own text counts for less, because menus and adverts are in it too
CLOSE = 0.4  # how far from an average screenshot (0) to the closest one (1) a match by meaning must be
EVEN_OUT = 60  # the usual value for joining ranked lists: being near the top of both beats being first in one


@dataclass(frozen=True)
class Wanted:
    meaning: str = ""
    words: list[str] = field(default_factory=list)
    genre: str = ""
    since: date | None = None
    until: date | None = None


@dataclass(frozen=True)
class Match:
    shot: SavedShot
    words: list[str]  # the wanted words it contains


def search(shots: Sequence[SavedShot], wanted: Wanted, vector: Sequence[float] | None = None) -> tuple[list[Match], int]:
    """The best matches, and how many screenshots fit the dates and category."""
    dated = [shot for shot in shots if (not wanted.since or shot.saved.date() >= wanted.since)
             and (not wanted.until or shot.saved.date() <= wanted.until)]
    fitting = [shot for shot in dated if not wanted.genre or shot.result.genre == wanted.genre]
    if not wanted.meaning and not wanted.words:
        return [Match(shot, []) for shot in fitting[:MOST]], len(fitting)
    found = _by_word(dated, wanted.words)
    # The category may be a wrong guess, so it moves its screenshots up without leaving the others out.
    ranks = [[n for n, _ in sorted(found.items(), key=lambda item: -item[1][0])],
             _by_meaning(dated, vector, all_of_them=bool(wanted.since or wanted.until)),
             [n for n, shot in enumerate(dated) if shot.result.genre == wanted.genre]]
    scores: Counter[int] = Counter()
    for order in ranks:
        for place, n in enumerate(order[:MOST * 2]):
            scores[n] += 1 / (EVEN_OUT + place)
    return [Match(dated[n], found[n][1] if n in found else []) for n, _ in scores.most_common(MOST)], len(fitting)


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

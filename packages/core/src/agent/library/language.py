"""Which language a question is in, and whether an answer is in the same one.

sarvam-105b often answers in Hinglish whatever language it was asked in, so this isn't left to it.
"""
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from .search import split_words


@dataclass(frozen=True)
class Language:
    name: str  # as the model is told
    alphabet: str = ""  # as Unicode names it, or empty if this app doesn't know


ENGLISH = Language("English", "LATIN")
HINGLISH = Language("Hinglish, which is Hindi written in English letters", "LATIN")
HINDI, MARATHI = Language("Hindi", "DEVANAGARI"), Language("Marathi", "DEVANAGARI")
BY_CODE = {  # the codes that Sarvam uses for what it hears
    "en-IN": ENGLISH, "hi-IN": HINDI, "bn-IN": Language("Bengali", "BENGALI"), "ta-IN": Language("Tamil", "TAMIL"),
    "te-IN": Language("Telugu", "TELUGU"), "kn-IN": Language("Kannada", "KANNADA"),
    "ml-IN": Language("Malayalam", "MALAYALAM"), "gu-IN": Language("Gujarati", "GUJARATI"),
    "pa-IN": Language("Punjabi", "GURMUKHI"), "od-IN": Language("Odia", "ORIYA"), "mr-IN": MARATHI,
    "ur-IN": Language("Urdu", "ARABIC"), "as-IN": Language("Assamese", "BENGALI"),
    "ne-IN": Language("Nepali", "DEVANAGARI"), "kok-IN": Language("Konkani", "DEVANAGARI"),
    "mai-IN": Language("Maithili", "DEVANAGARI"), "sa-IN": Language("Sanskrit", "DEVANAGARI")}
BY_NAME = {language.name.casefold(): language for language in BY_CODE.values()}
BY_ALPHABET = {language.alphabet: language for language in reversed(BY_CODE.values())}  # the first one listed wins


def _words(text: str) -> frozenset[str]:
    return frozenset(split_words(text))


# Common words that give a language away. Words that two of them share, such as "me", "is" and "do", are left out.
HINDI_IN_ENGLISH_LETTERS = _words(
    "aaj aap aapka aapke aapki aapko aapne aur batao bhi chahiye dikhao dhundo dhoondo ek hai hain hoon ho iska jo ka "
    "kab kahan kaise karo karna kaun ke ki kiya kiye ko koi kya kyun liye maine mein mera meri mila mile mili mujhe "
    "nahi nahin raha rahe rahi sab se sirf tha thi toh wala wale wali woh yeh")
ENGLISH_WORDS = _words(
    "a about all an and any anything are can did does find for found from give had has have here how i in it many my of on "
    "one or please saved should show that the there these this those was were what when where which who why with you your")
HINDI_WORDS = _words(
    "है हैं हूँ में के को से और नहीं मैंने मेरे मेरी मेरा मुझे वाला वाले वाली दिखाओ क्या कौन आपके आपका आपकी आपने यह मिला मिले मिली "
    "एक कैसे कोई किया लिए था थे थी")
MARATHI_WORDS = _words(
    "आहे आहेत आणि मध्ये मधील बद्दल बद्दलची बद्दलचा बद्दलचे माझ्या माझे माझी माझा मला मी काय कसे दाखवा दाखव कोणती कोणते "
    "नाही साठी केली केले केलेली तुम्ही तुमच्या तुमची तुमचे सापडली सापडले सापडला ही एक")
HINDI_WORDS, MARATHI_WORDS = HINDI_WORDS - MARATHI_WORDS, MARATHI_WORDS - HINDI_WORDS


@dataclass(frozen=True)
class _Clues:
    alphabet: str  # the most used one other than English letters, if any
    own: int  # words written in it
    english: int
    hinglish: int
    devanagari: Language | None


def _clues(text: str) -> _Clues:
    words = split_words(text)
    alphabets = Counter(found for word in words if (found := _alphabet(word)) not in ("", "LATIN"))
    alphabet, own = alphabets.most_common(1)[0] if alphabets else ("", 0)
    hindi, marathi = (sum(word in known for word in words) for known in (HINDI_WORDS, MARATHI_WORDS))
    return _Clues(alphabet, own, sum(word in ENGLISH_WORDS for word in words),
                  sum(word in HINDI_IN_ENGLISH_LETTERS for word in words),
                  HINDI if hindi > marathi else MARATHI if marathi > hindi else None)


def _alphabet(word: str) -> str:
    return next((unicodedata.name(c, "").split(" ")[0] for c in word if c.isalpha()), "")


def known_language(question: str, heard: str = "") -> Language | None:
    """The language of a question, or None if its words don't say. `heard` is the one Sarvam heard, if it was spoken."""
    clues, spoken = _clues(question), BY_CODE.get(heard)
    if clues.own:
        if spoken and spoken.alphabet == clues.alphabet:
            return spoken
        if clues.english > clues.own:
            return ENGLISH
        return clues.devanagari if clues.alphabet == "DEVANAGARI" else BY_ALPHABET.get(clues.alphabet)
    # Sarvam writes only English words in English letters, so a whole question in them was in English, whatever it heard.
    if clues.english > clues.hinglish:
        return ENGLISH
    if clues.hinglish > clues.english:
        return HINGLISH
    return spoken


def guess_language(question: str, guess) -> Language:
    """For a question whose words don't say, such as "Pinecone": the model's guess, where it is possible."""
    alphabet = _clues(question).alphabet or "LATIN"
    guess = guess.strip() if isinstance(guess, str) and re.fullmatch(r"[A-Za-z ]{2,30}", guess.strip()) else ""
    known = BY_NAME.get(guess.casefold())
    if alphabet != "LATIN":
        if known and known.alphabet == alphabet:
            return known
        return BY_ALPHABET.get(alphabet) or Language(guess if guess and not known else "the language of the question")
    if not guess or known in (ENGLISH, HINDI) or guess.casefold() == "hinglish":
        return ENGLISH  # the model sees Hinglish everywhere, and a real one has Hindi words
    return Language(f"{known.name}, written in English letters", "LATIN") if known else Language(guess)


def is_in(message: str, language: Language) -> bool:
    """Whether an answer is in this language, as far as its alphabet and common words show."""
    clues = _clues(message)
    if language == HINGLISH:
        return clues.hinglish >= max(clues.own, clues.english)
    if clues.hinglish >= 2 and clues.hinglish >= clues.english:
        return False
    if language.alphabet == "LATIN":
        return clues.own <= clues.english
    if not language.alphabet:
        return True
    if clues.alphabet != language.alphabet or clues.english > clues.own:
        return False
    return language not in (HINDI, MARATHI) or clues.devanagari in (None, language)

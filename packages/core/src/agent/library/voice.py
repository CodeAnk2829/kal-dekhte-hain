"""Talking with Kal: checks a recording before it is sent, and picks the language to answer in."""
import io
import unicodedata
import wave

from ..sarvam_api.client import SarvamError
from ..sarvam_api.replies import tidy
from .language import ENGLISH, is_in

RATE = 16_000  # samples a second, the rate Sarvam works best with
SHORTEST, LONGEST = 0.3, 30.0  # seconds. Sarvam takes no more than 30.
MOST_BYTES = int(LONGEST * RATE * 2) + 1024

# The languages Sarvam can speak, by the alphabet of the answer
LANGUAGES = {"DEVANAGARI": "hi-IN", "BENGALI": "bn-IN", "TAMIL": "ta-IN", "TELUGU": "te-IN", "KANNADA": "kn-IN",
             "MALAYALAM": "ml-IN", "GUJARATI": "gu-IN", "GURMUKHI": "pa-IN", "ORIYA": "od-IN"}
SAME_ALPHABET = {"mr-IN": "hi-IN"}  # Marathi is written like Hindi, so only the recording tells them apart


class BadRecording(SarvamError):
    """Nothing was sent, because there is nothing in it to hear."""


def hear(client, wav: bytes, longest_text: int) -> tuple[str, str]:
    """The question that was spoken, and its language. The recording isn't kept."""
    text, language = client.hear(wav, _seconds(wav))
    if not any(c.isalnum() for c in text):
        raise BadRecording("I couldn't make out any words. Try again, a little closer to the microphone.")
    return tidy(text, longest_text), language


def _seconds(wav: bytes) -> float:
    try:
        with wave.open(io.BytesIO(wav)) as file:
            shape = file.getnchannels(), file.getsampwidth(), file.getframerate()
            sound = file.readframes(MOST_BYTES)
    except (wave.Error, EOFError, ValueError):
        shape, sound = None, b""
    if shape != (1, 2, RATE):
        raise BadRecording("That recording can't be read. Try again, or type your question.")
    seconds = len(sound) / 2 / RATE
    if seconds > LONGEST:
        raise BadRecording(f"That was longer than {LONGEST:g} seconds. Try a shorter question.")
    if seconds < SHORTEST:
        raise BadRecording("That was too short to hear. Try again.")
    if not any(sound):
        raise BadRecording("The microphone sent no sound. Check that your browser may use it in System Settings > "
                           "Privacy & Security > Microphone.")
    return seconds


def spoken_language(message: str, heard: str) -> str:
    """The language to read a message out in, or nothing if Sarvam can't speak it."""
    alphabets = [unicodedata.name(c, "").split(" ")[0] for c in message if c.isalpha()]
    others = [alphabet for alphabet in alphabets if alphabet != "LATIN"]
    if not others:
        return ("en-IN" if is_in(message, ENGLISH) else "hi-IN") if alphabets else ""
    language = LANGUAGES.get(max(set(others), key=others.count), "")
    return heard if language and SAME_ALPHABET.get(heard) == language else language

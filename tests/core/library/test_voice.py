import io
import wave

import pytest

from agent.library.kal import Turn
from agent.library.voice import BadRecording, hear


def recording(seconds=2.0, sample=b"\x10\x05", channels=1, rate=16_000):
    file = io.BytesIO()
    with wave.open(file, "wb") as sound:
        sound.setnchannels(channels)
        sound.setsampwidth(2)
        sound.setframerate(rate)
        sound.writeframes(sample * int(seconds * rate) * channels)
    return file.getvalue()


class Ears:
    def __init__(self, text="hash ring"):
        self.text, self.seconds = text, []

    def hear(self, wav, seconds):
        self.seconds.append(seconds)
        return self.text, "en-IN"


def test_a_recording_is_measured_and_heard():
    assert hear(ears := Ears(), recording(2.5), 300) == ("hash ring", "en-IN") and ears.seconds == [2.5]


def test_a_long_question_is_shortened():
    assert len(hear(Ears("word " * 200), recording(), 300)[0]) <= 300


@pytest.mark.parametrize("wav,reason", [
    (b"", "can't be read"), (b"RIFF nonsense", "can't be read"), (recording(channels=2), "can't be read"),
    (recording(rate=48_000), "can't be read"), (recording(0.1), "too short"), (recording(31), "longer than 30"),
    (recording(sample=b"\0\0"), "no sound")])
def test_a_bad_recording_is_never_sent(wav, reason):
    with pytest.raises(BadRecording, match=reason):
        hear(ears := Ears(), wav, 300)
    assert ears.seconds == []


@pytest.mark.parametrize("text", ["", "  ", "...", "।"])
def test_a_recording_without_words_is_explained(text):
    with pytest.raises(BadRecording, match="any words"):
        hear(Ears(text), recording(), 300)


@pytest.mark.parametrize("message,heard,language", [
    ("You saved one post.", "", "en-IN"), ("Aapke paas ek post hai.", "", "hi-IN"),
    ("Token bucket वाला post मिला।", "hi-IN", "hi-IN"), ("ही पोस्ट सापडली.", "mr-IN", "mr-IN"),
    ("यह मिला।", "ta-IN", "hi-IN"), ("SQL பதிவு இதோ", "ta-IN", "ta-IN"), ("ఇదిగో", "", "te-IN"),
    ("یہ ملا", "ur-IN", ""), ("...", "", "")])
def test_the_language_to_answer_in(message, heard, language):
    assert Turn("q", message, heard=heard).spoken_in == language

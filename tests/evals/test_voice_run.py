import json

import evals.voice.run as voice
from tests.core.library.test_voice import recording


class Speech:
    """Hears exactly what it said."""

    class budget:
        run_spent = total_spent = 0.5

    def __init__(self):
        self.said = []

    def speak(self, text, language):
        self.said.append((text, language))
        return recording(1 + len(self.said) / 10)

    def hear(self, wav, seconds):
        return self.said[round(seconds * 10) - 11]


def test_nothing_is_sent_without_yes(capsys):
    voice.main([], client=(speech := Speech()))
    assert speech.said == [] and "Nothing was sent" in capsys.readouterr().out


def test_every_question_is_spoken_heard_and_scored(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(voice, "RUNS", tmp_path)
    monkeypatch.setattr(voice, "AT_ONCE", 1)
    voice.main(["--yes"], client=Speech(), convert=lambda sound: sound)
    out = capsys.readouterr().out
    assert "right language: 6/6" in out and "right words: 6/6" in out
    results, = tmp_path.glob("voice/*/results.json")
    assert len(json.loads(results.read_text())) == 6


def test_words_count_in_either_spelling():
    words = [["टोकन", "token"], ["बकेट", "bucket"]]
    assert voice.has_words("Token bucket वाला post दिखाओ", words) and not voice.has_words("टोकन वाला", words)
    assert voice.has_words("\u09b8\u099e\u09cd\u099a\u09af\u09bc", [["\u09b8\u099e\u09cd\u099a\u09df"]])

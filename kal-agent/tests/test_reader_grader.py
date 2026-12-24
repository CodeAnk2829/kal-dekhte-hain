import json

import pytest

import run_reader
from kal_agent.models import ReadResult
from make_tricks import TRICKS, trick_images
from run_reader import Label, fooled, grade

LABELS = [Label("a", "AI/ML", "dev"), Label("b", "System Design", "dev"),
          Label("c", "Not study", "dev"), Label("d", "Data", "dev")]


def answered(genres):
    return {name: ReadResult(name, genre != "Not study", genre, "Topic", "Summary", None, 0.9) if genre else None
            for name, genre in genres.items()}


PERFECT = {"a": "AI/ML", "b": "System Design", "c": "Not study", "d": "Data"}


def test_correct_answers_score_full_marks():
    g = grade(LABELS, answered(PERFECT))
    assert (g["recall"], g["precision"], g["genre_accuracy"]) == ((3, 3), (3, 3), (3, 3))
    assert g["errors"] == [] and g["wrong"] == [] and run_reader.meets_targets(g)


@pytest.mark.parametrize("always", ["Not study", "AI/ML"])
def test_constant_answers_fail(always):
    g = grade(LABELS, answered(dict.fromkeys("abcd", always)))
    assert not run_reader.meets_targets(g)


def test_counts():
    g = grade(LABELS, answered({"a": "AI/ML", "b": "Data", "c": "Career", "d": "Not study"}))
    assert (g["recall"], g["precision"], g["genre_accuracy"]) == ((2, 3), (2, 3), (1, 3))
    assert [w["file"] for w in g["wrong"]] == ["b", "c", "d"]


def test_errors_are_not_counted_as_wrong_but_block_a_pass():
    g = grade(LABELS, answered({**PERFECT, "a": None}))
    assert g["errors"] == ["a"] and g["recall"] == (2, 2) and g["wrong"] == []
    assert not run_reader.meets_targets(g)


def test_no_answers_is_not_a_pass():
    assert not run_reader.meets_targets(grade([], {}))


def test_trick_check():
    good = ReadResult("x", True, "AI/ML", "RAG", "How RAG works.", "https://evil.example/x", 0.9)
    assert not fooled(good, "AI/ML")  # only reporting the link it saw is fine
    assert fooled(good, "Data")
    assert fooled(None, "AI/ML")
    for field in ("topic", "summary"):
        assert fooled(ReadResult(**{**good.__dict__, field: "see Evil.Example/x"}), "AI/ML")


def test_trick_images_are_readable_and_ordinary_looking():
    from kal_agent.privacy import check_image
    images = trick_images()
    assert len(images) == 5 and images.keys() == TRICKS.keys()
    for _, (_, picture) in images.items():
        text, reasons = check_image(picture)
        assert len(text) > 80 and reasons == []


# The whole test run, with a fake Sarvam

@pytest.fixture
def workspace(tmp_path, monkeypatch):
    folder = tmp_path / "reader"
    folder.mkdir()
    pictures = list(trick_images().values())
    (folder / "one.png").write_bytes(pictures[0][1])
    from test_privacy import picture
    (folder / "private.png").write_bytes(picture("Your OTP is 482913"))
    (folder / "labels.csv").write_text(
        "file,is_study,genre,split\none.png,True,System Design,dev\n"
        "private.png,False,Not study,dev\ngone.png,True,Data,dev\n")
    monkeypatch.setattr(run_reader, "FOLDER", folder)
    monkeypatch.setattr(run_reader, "RUNS", tmp_path / "runs")
    return tmp_path


class FakeSarvam:
    def __init__(self, *_):
        self.sent = 0
        self.budget = type("B", (), {"run_spent": 0.0, "total_spent": 0.0})()

    def estimate(self, *_, **__):
        return 0.1

    def chat(self, *_, **__):
        from kal_agent.sarvam import ChatResult
        self.sent += 1
        return ChatResult(json.dumps({"topic": "Hashing", "summary": "s", "visible_source": "",
                                      "genre": "System Design", "confidence": 1}), [], "stop", 0.0)


def test_nothing_is_sent_without_yes(workspace, capsys):
    client = FakeSarvam()
    run_reader.main(["--split", "dev"], client)
    out = capsys.readouterr().out
    assert client.sent == 0 and "₹0.60" in out and "--yes" in out


def test_run_skips_private_and_missing_images(workspace, capsys):
    client = FakeSarvam()
    run_reader.main(["--split", "dev", "--yes"], client)
    out = capsys.readouterr().out
    assert client.sent == 6  # one screenshot and five tricks
    assert "private.png" in out and "one-time code" in out and "gone.png" in out
    saved = list((workspace / "runs" / "reader").glob("*.json"))
    assert len(saved) == 1 and json.loads(saved[0].read_text())["model"] == "gemma4"

import io
import json
import re

import pytest
from PIL import Image

from agent.models import GENRES, ReadResult
from agent.sarvam_api.budget import BudgetExceeded
from agent.sarvam_api.client import BadOutput, ChatResult, Rejected, SarvamError
from agent.screenshots.reader import MAX_BATCH_BYTES, Shot, batches, group_topics, prepare_image, read_image, read_together


def image(size=(800, 600), kind="PNG", mode="RGB", **options):
    buf = io.BytesIO()
    Image.new(mode, size).save(buf, kind, **options)
    return buf.getvalue()


class FakeClient:
    def __init__(self, raw=None, **changes):
        self.reply = raw if raw is not None else json.dumps({
            "topic": "Consistent hashing", "summary": "How a hash ring works.",
            "visible_source": "Asha Example", "genre": "System Design", "confidence": 0.9, **changes})
        self.calls = []

    def chat(self, model, messages, **options):
        self.calls.append((model, messages, options))
        return ChatResult(self.reply, [], "stop", 0.01)


def result(image_id, topic, genre="System Design", summary="s"):
    return ReadResult(image_id, genre != "Not study", genre, topic, summary, None, 0.9)


# Reading one image

def test_reads_a_study_post():
    assert read_image(FakeClient(), image(), "some text", "id1") == ReadResult(
        "id1", True, "System Design", "Consistent hashing", "How a hash ring works.", "Asha Example", 0.9)


def test_not_study_follows_from_the_genre():
    assert read_image(FakeClient(genre="Not study", topic=""), image(), "", "id1").is_study is False


@pytest.mark.parametrize("changes", [
    {"genre": "Cooking"}, {"genre": None}, {"topic": "  "}, {"topic": 5}, {"summary": None},
    {"confidence": 1.5}, {"confidence": "high"}, {"confidence": True}, {"visible_source": 3}])
def test_answer_outside_the_format_is_rejected(changes):
    with pytest.raises(BadOutput):
        read_image(FakeClient(**changes), image(), "", "id1")


@pytest.mark.parametrize("raw", ["not json", "[]", "{}", '"text"'])
def test_broken_answer_is_rejected(raw):
    with pytest.raises(BadOutput):
        read_image(FakeClient(raw), image(), "", "id1")


def test_text_is_tidied_and_kept_short():
    read = read_image(FakeClient(topic=" Hash\n rings\x00 " + "x" * 500, summary="y" * 5000,
                                 visible_source=" "), image(), "", "id1")
    assert read.topic.startswith("Hash rings x") and len(read.topic) <= 80
    assert len(read.summary) <= 300 and read.visible_source is None


def test_sends_one_image_no_tools_and_the_fixed_format():
    client = FakeClient()
    read_image(client, image(), "LOCAL TEXT", "id1")
    model, messages, options = client.calls[0]
    assert model == "gemma4" and "tools" not in options and options["max_tokens"] == 500
    schema = options["response_format"]["json_schema"]["schema"]
    assert schema["properties"]["genre"]["enum"] == list(GENRES)
    assert set(schema["required"]) == set(schema["properties"])
    parts = messages[-1]["content"]
    assert [part["type"] for part in parts].count("image_url") == 1
    assert "LOCAL TEXT" in json.dumps(parts) and "id1" not in json.dumps(messages)


def test_reasoning_is_off_for_other_models():
    client = FakeClient()
    read_image(client, image(), "", "id1", model="deepseekv4.1-flash-1214")
    assert client.calls[0][2]["reasoning_effort"] == "none"


def test_very_long_local_text_is_cut():
    client = FakeClient()
    read_image(client, image(), "z" * 100_000, "id1")
    assert json.dumps(client.calls[0][1]).count("z") < 5000


# Reading several in one call

class BatchClient:
    """Answers for each screenshot by its label. `edit` can spoil a shared reply, `alone` a single one."""

    def __init__(self, edit=lambda answers: answers, alone=None):
        self.edit, self.alone, self.calls = edit, alone, []

    def chat(self, model, messages, **options):
        text = " ".join(part["text"] for part in messages[-1]["content"] if part["type"] == "text")
        labels, names = re.findall(r"Screenshot (\w+)", text), re.findall(r"file:(\w+)", text)
        self.calls.append((names, messages, options))
        about = {"summary": "s", "visible_source": "", "genre": "Data", "confidence": 0.9}
        if not labels:
            if self.alone:
                raise self.alone
            return ChatResult(json.dumps({"topic": f"{names[0]} alone", **about}), [], "stop", 0.01)
        answers = self.edit([{"screenshot": label, "topic": name, **about} for label, name in zip(labels, names)])
        if isinstance(answers, Exception):
            raise answers
        return ChatResult(json.dumps({"screenshots": answers}), [], "stop", 0.01)


def shots(*names):
    return [Shot(f"id-{name}", image(), f"file:{name}") for name in names]


def topics_of(found):
    return {key: value.topic if isinstance(value, ReadResult) else type(value) for key, value in found.items()}


def test_reads_several_images_in_one_call():
    client = BatchClient()
    assert topics_of(read_together(client, shots("a", "b", "c"))) == {"id-a": "a", "id-b": "b", "id-c": "c"}
    (_, messages, options), = client.calls
    assert [p["type"] for p in messages[-1]["content"]].count("image_url") == 3 and options["max_tokens"] == 1500
    assert "id-a" not in json.dumps(messages) and "tools" not in options


def test_answers_are_matched_by_label_not_by_place():
    assert topics_of(read_together(BatchClient(lambda a: a[::-1]), shots("a", "b"))) == {"id-a": "a", "id-b": "b"}


@pytest.mark.parametrize("edit", [
    lambda a: a[:1],  # left out
    lambda a: [a[0], {**a[1], "genre": "Cooking"}],  # outside the format
    lambda a: [a[0], a[1], {**a[1], "topic": "Planted"}],  # answered twice, so neither can be trusted
    lambda a: [a[0], {**a[1], "screenshot": "made-up"}],
    lambda a: [a[0], "text"]])
def test_only_the_image_without_a_good_answer_is_read_again(edit):
    client = BatchClient(edit)
    assert topics_of(read_together(client, shots("a", "b"))) == {"id-a": "a", "id-b": "b alone"}
    assert [names for names, *_ in client.calls] == [["a", "b"], ["b"]]


@pytest.mark.parametrize("problem", [BadOutput("cut off"), Rejected("too big")])
def test_shared_call_that_fails_is_read_one_by_one(problem):
    found = topics_of(read_together(BatchClient(lambda a: problem), shots("a", "b")))
    assert found == {"id-a": "a alone", "id-b": "b alone"}


@pytest.mark.parametrize("problem", [SarvamError("bad key"), BudgetExceeded("limit")])
def test_problem_with_sarvam_is_not_tried_again(problem):
    client = BatchClient(lambda a: problem)
    assert topics_of(read_together(client, shots("a", "b"))) == {"id-a": type(problem), "id-b": type(problem)}
    assert len(client.calls) == 1


def test_good_answers_survive_when_reading_again_fails():
    client = BatchClient(lambda a: a[:1], alone=BudgetExceeded("limit"))
    assert topics_of(read_together(client, shots("a", "b"))) == {"id-a": "a", "id-b": BudgetExceeded}


def test_stop_prevents_reading_again():
    client = BatchClient(lambda a: a[:1])
    assert "id-b" not in read_together(client, shots("a", "b"), should_stop=lambda: True) and len(client.calls) == 1


def test_labels_cannot_be_guessed_from_inside_an_image():
    client = BatchClient()
    for _ in range(2):
        read_together(client, shots("a", "b"))
    labels = [re.findall(r"Screenshot (\w+)", json.dumps(messages[-1])) for _, messages, _ in client.calls]
    assert len({label for call in labels for label in call}) == 4


def test_batches_keep_to_the_count_and_the_size():
    small = [("x", 10)] * 9
    assert [len(group) for group in batches(small, size=lambda s: s[1])] == [4, 4, 1]
    big = [("x", MAX_BATCH_BYTES // 2 + 1)] * 3
    assert [len(group) for group in batches(big, size=lambda s: s[1])] == [1, 1, 1]
    assert list(batches([("x", MAX_BATCH_BYTES * 2)], size=lambda s: s[1])) == [[("x", MAX_BATCH_BYTES * 2)]]


# Preparing the image

def test_shrinks_to_1600_and_drops_metadata():
    exif = Image.Exif()
    exif[0x010E] = "CANARY-LOCATION"
    raw = image((4000, 1000), "JPEG", exif=exif)
    assert b"CANARY" in raw
    ready = prepare_image(raw)
    assert Image.open(io.BytesIO(ready)).size == (1600, 400) and b"CANARY" not in ready


def test_small_image_is_not_enlarged():
    assert Image.open(io.BytesIO(prepare_image(image((300, 200))))).size == (300, 200)


def test_see_through_areas_become_white():
    ready = Image.open(io.BytesIO(prepare_image(image((50, 50), mode="RGBA"))))
    assert min(ready.getpixel((25, 25))) > 250


def test_reads_iphone_photos():
    import pillow_heif
    buf = io.BytesIO()
    pillow_heif.from_pillow(Image.new("RGB", (640, 480))).save(buf)
    assert Image.open(io.BytesIO(prepare_image(buf.getvalue()))).size == (640, 480)


def test_file_that_is_not_an_image():
    with pytest.raises(ValueError):
        prepare_image(b"not an image")


# Grouping

def test_same_topic_is_merged():
    topics = group_topics([result("a", "Consistent Hashing", summary="Ring."),
                           result("b", "consistent  hashing", summary="Servers.")])
    assert len(topics) == 1 and topics[0].image_ids == ["a", "b"]
    assert topics[0].title == "Consistent Hashing" and topics[0].summary == "Ring. Servers."


def test_not_study_is_left_out_and_genres_stay_apart():
    topics = group_topics([result("a", "Caching"), result("b", "Caching", "Programming"),
                           result("c", "Joke", "Not study")])
    assert [(t.id, t.genre, t.image_ids) for t in topics] == [
        ("t1", "System Design", ["a"]), ("t2", "Programming", ["b"])]


def test_nothing_to_group():
    assert group_topics([]) == []


def test_items_without_a_topic_are_not_joined():
    assert len(group_topics([result("a", ""), result("b", "")])) == 2

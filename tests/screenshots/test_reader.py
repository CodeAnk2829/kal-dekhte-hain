import io
import json

import pytest
from PIL import Image

from agent.models import GENRES, ReadResult
from agent.sarvam_api.client import BadOutput, ChatResult
from agent.screenshots.reader import group_topics, prepare_image, read_image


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

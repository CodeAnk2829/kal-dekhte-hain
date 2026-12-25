from datetime import datetime

from kal_agent.apple.items import make_items
from kal_agent.models import Resource, Schedule, Session, Step, Topic
from tests.apple.samples import keys

TOPICS = [Topic("t1", "Hash rings", "System Design", "s", []), Topic("t2", "Caching", "System Design", "s", [])]
STEPS = [Step("t1", "Build a ring.", 2, [Resource("Guide", "https://site.example/a", "Clear.")]),
         Step("t2", "Explain it.", 1, [])]
SCHEDULE = Schedule([Session("t1", datetime(2027, 1, 4, 19), datetime(2027, 1, 4, 20)),
                     Session("t1", datetime(2027, 1, 6, 19), datetime(2027, 1, 6, 20))], ["t2"])


def test_one_event_a_session_and_one_reminder_a_topic():
    items = make_items(TOPICS, STEPS, SCHEDULE)
    assert [(i.kind, i.start.day, i.start.hour) for i in items] == [("event", 4, 19), ("event", 6, 19), ("reminder", 6, 20)]
    assert all("Hash rings" in i.title for i in items)
    assert items[0].end == datetime(2027, 1, 4, 20) and items[2].end is None
    for text in ("Build a ring.", "Guide", "https://site.example/a", "Clear."):
        assert text in items[0].notes and text in items[2].notes


def test_keys_are_different_and_do_not_change():
    first, again = make_items(TOPICS, STEPS, SCHEDULE), make_items(TOPICS, STEPS, SCHEDULE)
    assert len(keys(*first)) == 3 and [i.key for i in first] == [i.key for i in again]


def test_key_follows_the_topic_not_its_number():
    """t1 is a different topic in the next run."""
    renamed = [Topic("t1", "Something else", "Data", "s", [])]
    assert not keys(*make_items(renamed, STEPS, SCHEDULE)) & keys(*make_items(TOPICS, STEPS, SCHEDULE))

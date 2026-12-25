"""Turns a schedule into the exact items the user approves."""
import hashlib
import json

from ..models import Item, Schedule, Step, Topic


def make_items(topics: list[Topic], steps: list[Step], schedule: Schedule) -> list[Item]:
    """An event for each session, and a reminder at the end of each topic."""
    titles = {topic.id: topic.title for topic in topics}
    notes = {step.topic_id: _notes(step) for step in steps}
    items, finish = [], {}
    for session in schedule.sessions:
        title = titles[session.topic_id]
        items.append(Item(_key("event", title, session.start), "event", f"Study: {title}",
                          session.start, session.end, notes[session.topic_id]))
        finish[session.topic_id] = session.end
    for topic_id, end in finish.items():
        title = titles[topic_id]
        items.append(Item(_key("reminder", title, end), "reminder", f"Finish: {title}", end, None, notes[topic_id]))
    return items


def _notes(step: Step) -> str:
    links = [f"{resource.title}\n{resource.url}\n{resource.why}" for resource in step.resources]
    return "\n\n".join([f"Goal: {step.outcome}", *links])


def _key(kind: str, title: str, start) -> str:
    return hashlib.sha256(json.dumps([kind, title, start.isoformat()]).encode()).hexdigest()[:16]

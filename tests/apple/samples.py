from datetime import datetime

from kal_agent.models import Item


def item(name, kind="event", hour=19):
    start = datetime(2027, 1, 4, hour)
    return Item(f"key-{name}", kind, name, start, start.replace(hour=hour + 1) if kind == "event" else None, "notes")


A, B, R = item("A"), item("B"), item("R", "reminder")


def keys(*items):
    return {i.key for i in items}

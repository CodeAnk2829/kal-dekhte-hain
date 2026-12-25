"""Stand-ins shared by several test files."""
import io
import json

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from agent.sarvam_api.client import ChatResult

SYSTEM_FONT = "/System/Library/Fonts/SFNS.ttf"  # has a rupee sign, unlike Pillow's own font


def browser(app):
    """Visits an app at its own address, without following redirects by itself."""
    return TestClient(app, base_url="http://127.0.0.1", follow_redirects=False)


def picture(text, *, dark=False, size=34, kind="PNG"):
    ink, paper = ("white", "#15202b") if dark else ("black", "white")
    img = Image.new("RGB", (1200, 420), paper)
    ImageDraw.Draw(img).multiline_text((50, 50), text, fill=ink, spacing=18,
                                       font=ImageFont.truetype(SYSTEM_FONT, size))
    buf = io.BytesIO()
    img.save(buf, kind)
    return buf.getvalue()


def call(name, arguments, call_id="c1"):
    arguments = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}


def look(query="hash rings", call_id="c1"):
    return call("web_search", {"query": query}, call_id)


class Scripted:
    """Plays one list of tool calls, one text or one error per turn, repeating the last."""

    def __init__(self, *turns):
        self.turns_left, self.requests, self.options = list(turns), [], []

    def chat(self, model, messages, **options):
        self.requests.append(json.loads(json.dumps(messages)))
        self.options.append((model, options))
        turn = self.turns_left.pop(0) if len(self.turns_left) > 1 else self.turns_left[0]
        if isinstance(turn, Exception):
            raise turn
        if isinstance(turn, str):
            return ChatResult(turn, [], "stop", 0.01)
        return ChatResult("", turn, "tool_calls", 0.01)

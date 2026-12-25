"""The whole app with made-up services: no network, no credits, no real calendar."""
import hashlib
import html
import json
import re
import time
from datetime import datetime

from agent.sarvam_api.client import BadOutput, ChatResult
from agent.web.app import create_app
from agent.web.run import Services
from tests.helpers import call, look, picture

NOW = datetime(2027, 1, 1, 9)
FOUND = "https://site.example/found"
STUDY = {"genre": "System Design", "topic": "Consistent hashing", "summary": "How a hash ring works."}
NOT_STUDY = {"genre": "Not study", "topic": "", "summary": "A joke."}
IMAGES = {
    "study.png": STUDY,
    "sql.png": {"genre": "Data", "topic": "Window functions", "summary": "Ranking rows."},
    "joke.png": NOT_STUDY,
    "private.png": NOT_STUDY,
    "broken.png": BadOutput("cut off"),
}


class FakeBudget:
    run_spent, total_spent, total_cap, warning = 0.0, 12.0, 900.0, False


class FakeClient:
    """Reads by the file name that the fake text check passes along."""

    def __init__(self, images):
        self.images, self.budget = images, FakeBudget()
        self.read, self.planner_requests, self.before_reply = [], [], lambda: None
        self.hours, self.planner_error, self.reader_calls = 2, None, 0

    def estimate(self, *_, **__):
        return 0.1

    def chat(self, model, messages, **_):
        self.before_reply()
        self.budget.run_spent += 0.02
        if model == "gemma4":
            text = " ".join(part["text"] for part in messages[-1]["content"] if part["type"] == "text")
            names, labels = re.findall(r"file:(\S+)", text), re.findall(r"Screenshot (\w+)", text)
            self.read += names
            self.reader_calls += 1
            answers = [self.images[name] for name in names]
            for answer in answers:
                if isinstance(answer, Exception) and (not labels or not isinstance(answer, BadOutput)):
                    raise answer
            replies = [{"visible_source": "Asha Example", "confidence": 0.9, **answer} if isinstance(answer, dict)
                       else {} for answer in answers]
            reply = {"screenshots": [{"screenshot": label, **reply} for label, reply in zip(labels, replies)]
                     } if labels else replies[0]
            return ChatResult(json.dumps(reply), [], "stop", 0.02)
        self.planner_requests.append(json.loads(json.dumps(messages)))
        if self.planner_error:
            raise self.planner_error
        if messages[-1]["role"] != "tool":
            return ChatResult("", [look()], "tool_calls", 0.02)
        steps = [{"topic_id": t["id"], "hours": self.hours, "outcome": f"Explain {t['title']}.",
                  "resources": [{"url": FOUND, "why": "Clear."}]} for t in json.loads(messages[1]["content"])["topics"]]
        return ChatResult("", [call("submit_roadmap", {"steps": steps})], "tool_calls", 0.02)


class FakeStore:
    def __init__(self):
        self.items, self.error = {}, None

    def prepare(self, kinds):
        if self.error:
            raise self.error

    def create(self, item):
        self.items[item.key] = item
        return item.key

    def delete(self, kind, item_id):
        return self.items.pop(item_id, None) is not None


class AppRun:
    """Uses the app the way a person does: loads a page, then sends its form."""

    def __init__(self, tmp_path, images=IMAGES):
        self.folder = tmp_path / "shots"
        self.folder.mkdir(exist_ok=True)
        self.by_bytes = {}
        for n, name in enumerate(images):
            data = picture(f"{name} {n}", size=60)
            (self.folder / name).write_bytes(data)
            self.by_bytes[data] = name
        self.client, self.store, self.picked = FakeClient(images), FakeStore(), self.folder
        self.queries = []
        self.services = Services(
            pick_folder=lambda: self.picked, check_image=self._check, make_client=lambda: self.client,
            make_search=lambda: self._search, link_opens=lambda url: True, make_store=lambda: self.store,
            runs=tmp_path / "runs", now=lambda: NOW)
        self.app = create_app(self.services, "secret")
        self.browser = self.app.test_client()
        self.browser.get("/?token=secret")

    def _check(self, data):
        name = self.by_bytes[data]
        return f"file:{name}", ["one-time code"] if name == "private.png" else []

    def _search(self, query, sites):
        self.queries.append(query)
        return [{"title": "Found page", "url": FOUND, "content": "text"}]

    @property
    def page(self):
        """The current page, once any work has finished."""
        for _ in range(400):
            shown = self.browser.get("/").text
            if "data-live" not in shown:
                return shown
            time.sleep(0.01)
        raise AssertionError("still working")

    def send(self, path, **form):
        run_id = re.search(r'name="run" value="([^"]+)"', self.browser.get("/").text)
        self.browser.post(path, data={"run": run_id[1] if run_id else "", **form})
        return self.page

    def boxes(self, name):
        """value -> ticked, for each tick box with this name."""
        found = {}
        for tag in re.findall(r"<input[^>]*>", self.page):
            if f'name="{name}"' in tag and 'type="checkbox"' in tag:
                found[re.search(r'value="([^"]*)"', tag)[1]] = " checked" in tag
        return found

    def image_id(self, name):
        return hashlib.sha256((self.folder / name).read_bytes()).hexdigest()[:16]

    def ticked(self, name):
        return self.boxes("image")[self.image_id(name)]

    def pick_folder(self):
        return self.send("/folder")

    def approve(self, names):
        return self.send("/images", image=[self.image_id(name) for name in names])

    def topic_form(self, **changes):
        form = {"keep": ["t1"], "title-t1": "Consistent hashing",
                "start": "2027-01-04", "deadline": "2027-01-31", "days": ["0", "2", "4"], "start_time": "19:00",
                "session_minutes": "60", "hours_per_week": "3"}
        return form | changes

    def sorted_as(self):
        """file name -> the category chosen for it on the topics page."""
        found = {}
        for image_id, options in re.findall(r'<select name="category-([^"]+)">(.*?)</select>', self.page, re.S):
            name = next(p.name for p in self.app.current_run().pictures.values() if p.id == image_id)
            found[name] = html.unescape(re.search(r"<option selected>([^<]+)", options)[1])
        return found

    def move(self, categories, button="move", **changes):
        chosen = {f"category-{self.image_id(name)}": category for name, category in categories.items()}
        return self.send("/topics", **self.topic_form(**changes), **chosen, **({button: "yes"} if button else {}))

    def go_to_topics(self, names=("study.png",)):
        self.pick_folder()
        return self.approve(list(names))

    def go_to_roadmap(self, **changes):
        self.go_to_topics()
        return self.send("/topics", **self.topic_form(**changes))

    def add_items(self, keys=None):
        return self.send("/items", item=list(self.boxes("item")) if keys is None else keys)

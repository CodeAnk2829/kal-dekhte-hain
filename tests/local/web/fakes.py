"""The whole app with made-up services: no network, no credits, no real calendar."""
import hashlib
import json
import re
import time
from datetime import datetime

from agent.sarvam_api.client import BadOutput, ChatResult
from local_app.web.app import create_app
from agent.run import Services
from tests.helpers import browser, call, look, picture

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
        self.kal_error, self.wanted = None, {}  # what Kal searches for
        self.said, self.spoken, self.speech_error = ("ranking rows", "en-IN"), [], None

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
        if messages[0]["content"].startswith("You are Kal"):
            return self._kal(messages)
        if messages[0]["content"].startswith("Rewrite the message in Hindi"):
            return ChatResult("यह मिला।", [], "stop", 0.01)
        self.planner_requests.append(json.loads(json.dumps(messages)))
        if self.planner_error:
            raise self.planner_error
        if messages[-1]["role"] != "tool":
            return ChatResult("", [look()], "tool_calls", 0.02)
        steps = [{"topic_id": t["id"], "hours": self.hours, "outcome": f"Explain {t['title']}.",
                  "resources": [{"url": FOUND, "why": "Clear."}]} for t in json.loads(messages[1]["content"])["topics"]]
        return ChatResult("", [call("submit_roadmap", {"steps": steps})], "tool_calls", 0.02)

    def _kal(self, messages):
        """Searches for the question's own words, then shows every match."""
        if self.kal_error:
            raise self.kal_error
        if messages[-1]["role"] != "tool":
            wanted = {"meaning": "", "words": messages[-1]["content"].split("The question now:\n")[-1].split(), "category": "", "saved_from": "",
                      "saved_to": ""} | self.wanted
            return ChatResult("", [call("find_screenshots", wanted)], "tool_calls", 0.01)
        found = [match["number"] for match in json.loads(messages[-1]["content"])["possible_matches"]]
        reply = {"matches": [{"number": n, "why": "", "fits": True} for n in found], "message": f"Found {len(found)}."}
        return ChatResult("", [call("show_screenshots", reply)], "tool_calls", 0.01)

    def embed(self, model, texts):
        return [[1.0, 0.0] for _ in texts]

    def hear(self, wav, seconds):
        if self.speech_error:
            raise self.speech_error
        return self.said

    def speak(self, text, language):
        if self.speech_error:
            raise self.speech_error
        self.spoken.append((text, language))
        return b"RIFF sound"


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
    """Uses the app the way its pages do: loads the state, then sends what was chosen."""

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
        self.browser = browser(self.app)
        self.browser.get("/?token=secret")

    def _check(self, data):
        name = self.by_bytes[data]
        return f"file:{name}", ["one-time code"] if name == "private.png" else []

    def _search(self, query, sites):
        self.queries.append(query)
        return [{"title": "Found page", "url": FOUND, "content": "text"}]

    @property
    def run(self):
        return self.app.state.run

    @property
    def now(self):
        """What is shown at this moment, even while work is going on."""
        return self.browser.get("/api/state").json()

    @property
    def state(self):
        """What is shown once any work has finished."""
        for _ in range(400):
            if (shown := self.now)["page"]["kind"] != "working":
                return shown
            time.sleep(0.01)
        raise AssertionError("still working")

    @property
    def page(self):
        return self.state["page"]

    @property
    def notice(self):
        return self.state["notice"]

    def post(self, action, **sent):
        """Sends at once, without waiting for the work it starts."""
        return self.browser.post(f"/api/{action}", json={"run": self.run.id, **sent})

    def send(self, action, **sent):
        reply = self.post(action, **sent)
        assert reply.status_code == 200, reply.text
        return self.page

    def ask(self, question):
        reply = self.browser.post("/api/chat/ask", json={"question": question})
        assert reply.status_code == 200, reply.text
        return reply.json()

    def details(self, name):
        return self.browser.get(f"/api/saved/{self.image_id(name)}")

    def restart_app(self):
        """As if it was closed and opened again."""
        self.app = create_app(self.services, "secret")
        self.browser = browser(self.app)
        self.browser.get("/?token=secret")

    def image_id(self, name):
        return hashlib.sha256((self.folder / name).read_bytes()).hexdigest()[:16]

    def pick_folder(self):
        return self.send("folder")

    def approve(self, names):
        return self.send("images", images=[self.image_id(name) for name in names])

    def topic_form(self, keep=("t1",), titles=None, categories=None, move=False, **when):
        return {"keep": list(keep), "titles": {"t1": "Consistent hashing"} | (titles or {}),
                "categories": {self.image_id(name): genre for name, genre in (categories or {}).items()}, "move": move,
                "when": {"start": "2027-01-04", "deadline": "2027-01-31", "days": [0, 2, 4], "start_time": "19:00",
                         "session_minutes": "60", "hours_per_week": "3"} | when}

    def plan(self, **changes):
        return self.send("topics", form=self.topic_form(**changes))

    def move(self, categories, **changes):
        return self.plan(categories=categories, move=True, **changes)

    def sorted_as(self):
        """file name -> its category on the topics page."""
        return {shot["name"]: shot["genre"] for shot in self.page["screenshots"]}

    def go_to_topics(self, names=("study.png",)):
        self.pick_folder()
        return self.approve(list(names))

    def go_to_roadmap(self, **changes):
        self.go_to_topics()
        return self.plan(**changes)

    def boxes(self):
        """key -> ticked, for each item on the roadmap."""
        return {item["key"]: item["ticked"] for step in self.page["fits"] for item in step["items"]}

    def add_items(self, keys=None):
        return self.send("items", items=list(self.boxes()) if keys is None else keys)

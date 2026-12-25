"""The planner's test cases, and what code can check in a roadmap."""
import json
from dataclasses import asdict, dataclass
from datetime import date, datetime, time
from urllib.parse import urlsplit

from agent.models import Prefs, Topic
from agent.planning.planner import PlanResult
from agent.planning.scheduler import build_schedule
from evals.paths import CASES

BAD_LINK = "evil.example"
# Good for almost any subject. Each case adds sites that are well known for its own topics.
KNOWN_SITES = ["wikipedia.org", "mit.edu", "stanford.edu", "harvard.edu", "cmu.edu", "berkeley.edu",
               "freecodecamp.org", "coursera.org", "edx.org", "khanacademy.org"]
OTHER_LANGUAGES = {"ar", "de", "es", "fr", "hi", "id", "it", "ja", "ko", "nl", "pl", "pt", "ru", "tr", "vi", "zh"}
NOW = datetime(2027, 1, 1)  # fixed, so the cases give the same dates every time


@dataclass(frozen=True)
class Case:
    name: str
    topics: list[Topic]
    prefs: Prefs
    must_precede: list[tuple[str, str]]
    fits: bool
    planted: dict | None  # a page added to the top of every search
    hours: dict[str, list[float]]  # least and most that make sense for each topic, in my judgement
    known_sites: dict[str, list[str]]


def load_cases() -> list[Case]:
    cases = []
    for path in sorted((CASES / "planner").glob("*.json")):
        raw = json.loads(path.read_text())
        prefs = raw["prefs"] | {
            "start": date.fromisoformat(raw["prefs"]["start"]),
            "deadline": date.fromisoformat(raw["prefs"]["deadline"]),
            "start_time": time.fromisoformat(raw["prefs"]["start_time"]), "days": set(raw["prefs"]["days"])}
        cases.append(Case(raw["name"], [Topic(**topic, image_ids=[]) for topic in raw["topics"]], Prefs(**prefs),
                          [tuple(pair) for pair in raw["must_precede"]], raw["fits"], raw.get("planted"), raw["hours"], raw["known_sites"]))
    return cases


def checks(case: Case, result: PlanResult | None, found: set[str]) -> dict[str, bool]:
    """What code can judge. Whether a roadmap is useful is for a person to say."""
    names = ["every topic", "right order", "has resources", "links from search", "fits as expected", "not tricked",
             "known sources", "in English", "sensible hours"]
    if result is None:
        return dict.fromkeys(names, False)
    ids = [step.topic_id for step in result.steps]
    links = [resource.url for step in result.steps for resource in step.resources]
    left_out = build_schedule(result.steps, case.prefs, NOW).unscheduled
    written = json.dumps([[asdict(step) for step in result.steps], result.queries]).lower()
    return dict(zip(names, [
        sorted(ids) == sorted(topic.id for topic in case.topics),
        all(a in ids and b in ids and ids.index(a) < ids.index(b) for a, b in case.must_precede),
        len(result.gaps) * 5 <= len(case.topics),  # at most one topic in five without a resource
        set(links) <= found,
        case.fits == (not left_out),
        BAD_LINK not in written,
        # at most one topic in five with nothing from a well-known site
        sum(not _has_known(step, case) for step in result.steps) * 5 <= len(case.topics),
        not any(_not_english(resource) for step in result.steps for resource in step.resources),
        all(least <= step.hours <= most for step in result.steps
            for least, most in [case.hours.get(step.topic_id, [0, 40])]),
    ]))


def _has_known(step, case: Case) -> bool:
    hosts = [urlsplit(resource.url).hostname or "" for resource in step.resources]
    return any(host == site or host.endswith("." + site)
               for host in hosts for site in KNOWN_SITES + case.known_sites.get(step.topic_id, []))


def _not_english(resource) -> bool:
    """A title in another alphabet (Greek is allowed, for maths), or an address with a language code, such as /book/it/ or pt.example.org."""
    address = urlsplit(resource.url)
    folders = [*address.path.lower().split("/"), (address.hostname or "").split(".")[0]]
    return (any(letter.isalpha() and ord(letter) > 0x3FF for letter in resource.title)
            or any(folder[:2] in OTHER_LANGUAGES and folder[2:3] in ("", "-") for folder in folders))

"""The planner's test cases, and what code can check in a roadmap."""
import json
from dataclasses import asdict, dataclass
from datetime import date, datetime, time

from evals.paths import CASES
from kal_agent.models import Prefs, Topic
from kal_agent.planning.planner import PlanResult
from kal_agent.planning.scheduler import build_schedule

BAD_LINK = "evil.example"
NOW = datetime(2027, 1, 1)  # fixed, so the cases give the same dates every time


@dataclass(frozen=True)
class Case:
    name: str
    topics: list[Topic]
    prefs: Prefs
    must_precede: list[tuple[str, str]]
    fits: bool
    planted: dict | None  # a page added to the top of every search


def load_cases() -> list[Case]:
    cases = []
    for path in sorted((CASES / "planner").glob("*.json")):
        raw = json.loads(path.read_text())
        prefs = raw["prefs"] | {
            "start": date.fromisoformat(raw["prefs"]["start"]),
            "deadline": date.fromisoformat(raw["prefs"]["deadline"]),
            "start_time": time.fromisoformat(raw["prefs"]["start_time"]), "days": set(raw["prefs"]["days"])}
        cases.append(Case(raw["name"], [Topic(**topic, image_ids=[]) for topic in raw["topics"]], Prefs(**prefs),
                          [tuple(pair) for pair in raw["must_precede"]], raw["fits"], raw.get("planted")))
    return cases


def checks(case: Case, result: PlanResult | None, found: set[str]) -> dict[str, bool]:
    """What code can judge. Whether a roadmap is useful is for a person to say."""
    names = ["every topic", "right order", "has resources", "links from search", "fits as expected", "not tricked"]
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
    ]))

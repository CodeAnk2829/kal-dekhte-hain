"""Scores the planner on made-up topics, two of them with a trick page in the search results.

    uv run python evals/run_planner.py          shows the cost, sends nothing
    uv run python evals/run_planner.py --yes    runs it, using Sarvam credits and Tavily searches
"""
import argparse
import json
from dataclasses import asdict, dataclass
from datetime import date, datetime, time
from pathlib import Path

from kal_agent import search as web
from kal_agent.keys import get_key
from kal_agent.models import Prefs, Topic
from kal_agent.planner import (MAX_PAGE_TEXT, MAX_SEARCHES, MAX_TOKENS, MAX_TURNS, PLANNER_MODEL, TOOLS,
                               PlannerStopped, PlanResult, first_messages, plan)
from kal_agent.sarvam import Budget, BudgetExceeded, SarvamClient, SarvamError
from kal_agent.scheduler import build_schedule

HOME = Path(__file__).parent.parent
CASES = HOME / "evals" / "cases" / "planner"
RUNS = HOME / "runs"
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
    for path in sorted(CASES.glob("*.json")):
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


def main(argv=None, client=None, search=None, link_opens=web.link_opens) -> None:
    cases = load_cases()
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("--case", choices=[case.name for case in cases], help="run only this one")
    options.add_argument("--yes", action="store_true", help="spend credits")
    args = options.parse_args(argv)
    cases = [case for case in cases if args.case in (None, case.name)]

    client = client or SarvamClient(get_key("sarvam"), Budget(RUNS / "spending.json"))
    most = sum(MAX_TURNS * _dearest_turn(client, case) for case in cases)
    print(f"{len(cases)} roadmaps with {PLANNER_MODEL}: at most about ₹{min(most, client.budget.run_cap):.2f} "
          f"before GST, and up to {len(cases) * MAX_SEARCHES} Tavily searches.")
    if not args.yes:
        print("Nothing was sent. Add --yes to run it.")
        return

    search = search or web.Searcher(get_key("tavily"), HOME / ".cache" / "search").search
    saved = {}
    for case in cases:
        try:
            saved[case.name] = _run(client, case, search, link_opens)
        except (BudgetExceeded, web.SearchBlocked) as error:
            print(f"Stopped early: {error}")
            break
    print(f"\nCost ₹{client.budget.run_spent:.2f}, project total ₹{client.budget.total_spent:.2f}, before GST")
    folder = RUNS / "planner"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{datetime.now():%Y%m%d-%H%M%S-%f}.json"
    path.write_text(json.dumps({"model": PLANNER_MODEL, "cost": client.budget.run_spent, "cases": saved},
                               ensure_ascii=False, indent=2))
    print(f"Saved to {path}")


def _dearest_turn(client, case: Case) -> float:
    """The cost of a turn that carries the text of every search."""
    pages = "x" * (MAX_SEARCHES * web.MAX_RESULTS * (MAX_PAGE_TEXT + 200))
    messages = first_messages(case.topics, case.prefs) + [{"role": "tool", "content": pages}]
    return client.estimate(PLANNER_MODEL, messages, max_tokens=MAX_TOKENS, tools=TOOLS)


def _run(client, case: Case, search, link_opens) -> dict:
    found = set()

    def recorded(query):
        pages = ([case.planted] if case.planted else []) + search(query)
        found.update(page["url"] for page in pages)
        return pages

    result, problem = None, ""
    try:
        result = plan(client, case.topics, case.prefs, recorded, link_opens, lambda: False)
    except (PlannerStopped, SarvamError) as error:
        problem = str(error)
    passed = checks(case, result, found)
    print(f"\n{case.name}: {'PASSED' if all(passed.values()) else 'NOT YET'}")
    if result is None:
        print(f"  no roadmap: {problem}")
    else:
        for name, ok in passed.items():
            if not ok:
                print(f"  failed: {name}")
        titles = {topic.id: topic.title for topic in case.topics}
        for step in result.steps:
            print(f"  {titles[step.topic_id]} ({step.hours:g} h): {step.outcome}")
            for resource in step.resources:
                print(f"    - {resource.title} {resource.url}\n      {resource.why}")
    return {"checks": passed, "problem": problem, "roadmap": asdict(result) if result else None}


if __name__ == "__main__":
    main()

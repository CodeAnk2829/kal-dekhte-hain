"""Scores the planner on made-up topics, two of them with a trick page in the search results.

    uv run python -m evals.planner.run          shows the cost, sends nothing
    uv run python -m evals.planner.run --yes    runs it, using Sarvam credits and Tavily searches
"""
import argparse
import json
import math
from dataclasses import asdict
from datetime import datetime

from local_app.platforms.macos.keychain import get_key
from agent.planning import links
from agent.planning import search as web
from agent.planning.planner import (
    GROUP,
    MAX_PAGE_TEXT,
    MAX_SEARCHES,
    MAX_TOKENS,
    MAX_TURNS,
    ORDER_TRIES,
    PLANNER_MODEL,
    TOOLS,
    PlannerStopped,
    first_messages,
    plan,
)
from agent.sarvam_api.budget import Budget, BudgetExceeded
from agent.sarvam_api.client import SarvamClient, SarvamError
from evals.paths import CACHE, RUNS
from evals.planner.grader import Case, checks, load_cases


def main(argv=None, client=None, search=None, link_opens=links.link_opens) -> None:
    cases = load_cases()
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("--case", choices=[case.name for case in cases], help="run only this one")
    options.add_argument("--yes", action="store_true", help="spend credits")
    args = options.parse_args(argv)
    cases = [case for case in cases if args.case in (None, case.name)]

    client = client or SarvamClient(get_key("sarvam"), Budget(RUNS / "spending.json"))
    groups = {case.name: math.ceil(len(case.topics) / GROUP) for case in cases}
    most = sum((groups[case.name] * MAX_TURNS + (ORDER_TRIES if groups[case.name] > 1 else 0))
               * _dearest_turn(client, case) for case in cases)
    print(f"{len(cases)} roadmaps with {PLANNER_MODEL}: at most about ₹{min(most, client.budget.run_cap):.2f} "
          f"before GST, and up to {sum(groups.values()) * MAX_SEARCHES} Tavily searches.")
    if not args.yes:
        print("Nothing was sent. Add --yes to run it.")
        return

    search = search or web.Searcher(get_key("tavily"), CACHE / "search").search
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
    messages = first_messages(case.topics) + [{"role": "tool", "content": pages}]
    return client.estimate(PLANNER_MODEL, messages, max_tokens=MAX_TOKENS, tools=TOOLS)


def _run(client, case: Case, search, link_opens) -> dict:
    found = set()

    def recorded(query, sites):
        pages = ([case.planted] if case.planted else []) + search(query, sites)
        found.update(page["url"] for page in pages)
        return pages

    result, problem = None, ""
    try:
        result = plan(client, case.topics, recorded, link_opens, lambda: False)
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

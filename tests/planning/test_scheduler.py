import random
from collections import Counter
from dataclasses import replace
from datetime import date, datetime, time, timedelta

import pytest

from kal_agent.models import Prefs, Step
from kal_agent.planning.scheduler import build_schedule

NOW = datetime(2027, 1, 1, 9, 0)
PREFS = Prefs(start=date(2027, 1, 4), deadline=date(2027, 1, 17), days={0, 2, 4},  # Mon, Wed, Fri
              start_time=time(19, 0), session_minutes=60, hours_per_week=3)


def step(topic_id, hours):
    return Step(topic_id, "outcome", hours, [])


def days(schedule):
    return [(s.topic_id, s.start.day) for s in schedule.sessions]


def minutes(schedule):
    return [(s.end - s.start).total_seconds() / 60 for s in schedule.sessions]


def test_places_topics_in_order():
    s = build_schedule([step("A", 3), step("B", 2)], PREFS, NOW)
    assert days(s) == [("A", 4), ("A", 6), ("A", 8), ("B", 11), ("B", 13)]
    assert s.sessions[0].start == datetime(2027, 1, 4, 19) and s.unscheduled == []


def test_reports_what_does_not_fit():
    s = build_schedule([step("A", 3), step("B", 2)], replace(PREFS, deadline=date(2027, 1, 8)), NOW)
    assert {x.topic_id for x in s.sessions} == {"A"} and s.unscheduled == ["B"]


def test_topic_that_only_partly_fits_is_left_out_with_all_later_ones():
    s = build_schedule([step("A", 1), step("B", 10), step("C", 1)], PREFS, NOW)
    assert days(s) == [("A", 4)] and s.unscheduled == ["B", "C"]


def test_deadline_day_counts():
    s = build_schedule([step("A", 3)], replace(PREFS, deadline=date(2027, 1, 8)), NOW)
    assert s.sessions[-1].start.day == 8


def test_weekly_limit():
    s = build_schedule([step("A", 4)], replace(PREFS, hours_per_week=2), NOW)
    assert [x.start.day for x in s.sessions] == [4, 6, 11, 13]


def test_session_is_shortened_to_use_up_the_week():
    s = build_schedule([step("A", 3)], replace(PREFS, hours_per_week=1.5), NOW)
    assert [x.start.day for x in s.sessions] == [4, 6, 11, 13] and minutes(s) == [60, 30, 60, 30]


def test_weekly_limit_below_one_session_still_works():
    s = build_schedule([step("A", 1)], replace(PREFS, hours_per_week=0.5), NOW)
    assert [x.start.day for x in s.sessions] == [4, 11] and minutes(s) == [30, 30]


def test_week_runs_monday_to_sunday():
    prefs = replace(PREFS, start=date(2027, 1, 10), days={6, 0}, hours_per_week=1)
    s = build_schedule([step("A", 2)], prefs, NOW)
    assert [x.start.day for x in s.sessions] == [10, 11]


def test_last_session_is_shorter():
    assert minutes(build_schedule([step("A", 1.5)], PREFS, NOW)) == [60, 30]


def test_no_session_is_under_15_minutes():
    assert minutes(build_schedule([step("A", 1.1)], PREFS, NOW)) == [60, 15]
    # 3 hours 5 minutes a week leaves 5 minutes, too short to use
    s = build_schedule([step("A", 4)], replace(PREFS, days={0, 1, 2, 3}, hours_per_week=37 / 12), NOW)
    assert [x.start.day for x in s.sessions] == [4, 5, 6, 11]


def test_skips_times_already_past():
    assert build_schedule([step("A", 1)], PREFS, datetime(2027, 1, 4, 20)).sessions[0].start.day == 6
    assert build_schedule([step("A", 1)], PREFS, datetime(2027, 1, 4, 18)).sessions[0].start.day == 4


def test_start_date_long_ago():
    s = build_schedule([step("A", 1)], replace(PREFS, start=date(2026, 1, 1)), datetime(2027, 1, 5))
    assert s.sessions[0].start.day == 6


def test_deadline_already_past_leaves_everything_out():
    s = build_schedule([step("A", 1)], PREFS, datetime(2027, 3, 1))
    assert s.sessions == [] and s.unscheduled == ["A"]


def test_no_topics():
    s = build_schedule([], PREFS, NOW)
    assert (s.sessions, s.unscheduled) == ([], [])


@pytest.mark.parametrize("changes,words", [
    ({"days": set()}, "day"), ({"days": {7}}, "day"),
    ({"session_minutes": 10}, "session"), ({"session_minutes": 600}, "session"),
    ({"hours_per_week": 0.1}, "week"), ({"hours_per_week": 200}, "week"),
    ({"hours_per_week": float("nan")}, "week"),
    ({"deadline": date(2027, 1, 3)}, "deadline"),
    ({"deadline": date(2099, 1, 1)}, "deadline"),
])
def test_impossible_settings_are_explained(changes, words):
    with pytest.raises(ValueError, match=words):
        build_schedule([step("A", 1)], replace(PREFS, **changes), NOW)


def test_rules_hold_for_many_random_plans():
    rng = random.Random(6)
    left_out = 0
    for _ in range(1000):
        steps = [step(f"t{n}", rng.randint(1, 30) / 2) for n in range(rng.randint(1, 8))]
        start = date(2027, 1, 1) + timedelta(rng.randint(0, 400))
        prefs = Prefs(start, start + timedelta(rng.randint(0, 120)), set(rng.sample(range(7), rng.randint(1, 7))),
                      time(rng.randint(0, 23), rng.choice([0, 30])), rng.randint(15, 240), rng.randint(1, 40) / 2)
        now = datetime.combine(start, time(12)) + timedelta(rng.randint(-10, 10))
        s = build_schedule(steps, prefs, now)

        done = list(dict.fromkeys(x.topic_id for x in s.sessions))
        assert done + s.unscheduled == [x.topic_id for x in steps]
        left_out += bool(s.unscheduled)
        studied, weeks = Counter(), Counter()
        for x in s.sessions:
            length = (x.end - x.start).total_seconds() / 60
            assert 15 <= length <= prefs.session_minutes
            assert x.start >= now and x.start.time() == prefs.start_time
            assert prefs.start <= x.start.date() <= prefs.deadline and x.start.weekday() in prefs.days
            studied[x.topic_id] += length
            weeks[x.start.isocalendar()[:2]] += length
        dates = [x.start.date() for x in s.sessions]
        assert dates == sorted(set(dates))
        assert all(total <= prefs.hours_per_week * 60 for total in weeks.values())
        for x in steps:
            if x.topic_id in done:
                assert 0 <= studied[x.topic_id] - x.hours * 60 < 15
    assert 200 < left_out < 900  # both outcomes were really tried

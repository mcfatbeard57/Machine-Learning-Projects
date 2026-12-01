from datetime import date, timedelta

from habitat.streaks import compute_streak

TODAY = date(2026, 12, 1)


def days(*offsets, value=10.0):
    return {TODAY - timedelta(days=o): value for o in offsets}


def test_streak_counts_back_from_yesterday_when_today_not_done():
    s = compute_streak(days(1, 2, 3, 5), 5, TODAY, "x", "X", "u")
    assert s.current == 3
    assert not s.done_today and s.at_risk
    assert s.best == 3


def test_streak_includes_today_once_done():
    s = compute_streak(days(0, 1, 2), 5, TODAY, "x", "X", "u")
    assert s.current == 3 and s.done_today and not s.at_risk
    assert s.milestone == 3


def test_below_target_breaks_streak():
    vals = days(1, 2, 3)
    vals[TODAY - timedelta(days=2)] = 1.0
    s = compute_streak(vals, 5, TODAY, "x", "X", "u")
    assert s.current == 1
    assert s.best == 1


def test_broke_yesterday_and_best_kept():
    s = compute_streak(days(*range(2, 12)), 5, TODAY, "x", "X", "u")
    assert s.current == 0 and s.broke_yesterday
    assert s.best == 10
    assert not s.at_risk  # nothing left to lose


def test_history_window_has_35_days_oldest_first():
    s = compute_streak(days(0), 5, TODAY, "x", "X", "u")
    assert len(s.history) == 35
    assert s.history[-1]["day"] == TODAY.isoformat() and s.history[-1]["met"]


def test_average_goal_at_target_mid_window_is_bloom_not_harvest(env):
    from habitat.vision import evaluate_goal

    settings, store = env
    store.upsert_steps([(TODAY - timedelta(days=i), 12000) for i in range(1, 10)], source="manual")
    goal = {"id": "g", "title": "10k", "metric": "steps_avg", "target": 10000, "horizon_weeks": 6, "start": (TODAY - timedelta(days=10)).isoformat(), "manual_progress": None}
    g = evaluate_goal(goal, store, TODAY, 7.0, 0)
    assert g["progress"] == 1.0 and g["on_track"] and g["phase"] == "bloom"
    cumulative = {**goal, "metric": "steps_total", "target": 50000}
    assert evaluate_goal(cumulative, store, TODAY, 7.0, 0)["phase"] == "harvest"

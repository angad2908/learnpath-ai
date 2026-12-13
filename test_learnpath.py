"""Run:  pytest -q"""
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).resolve().parent.parent))
from learnpath import Catalog, LearningService, db  # noqa: E402
from learnpath.models import (MASTERY_THRESHOLD, Card, bkt_update, choose_question,  # noqa: E402
                              sm2, target_difficulty)
from learnpath.tutor import Tutor  # noqa: E402


@pytest.fixture
def svc():
    return LearningService(db.connect(":memory:"), seed=7)


@pytest.fixture
def learner(svc):
    return svc.onboard("Angad", "IBM interview", ["python", "sql"], 30, "Balanced")


# ---------- content ----------
def test_catalog_loads_and_orders_prereqs():
    cat = Catalog()
    assert {"python", "sql"} <= set(cat.courses)
    order = [t.id for t in cat.topological_order()]
    for t in cat.topics.values():
        for p in t.prereqs:
            assert order.index(p) < order.index(t.id)


def test_every_topic_has_all_difficulties():
    for t in Catalog().topics.values():
        assert {q.difficulty for q in t.questions} >= {1, 2, 3}, t.id


# ---------- models ----------
def test_bkt_moves_in_right_direction():
    assert bkt_update(0.5, True) > 0.5
    assert bkt_update(0.5, False) < 0.5
    # a correct hard answer is stronger evidence than a correct easy one
    assert bkt_update(0.5, True, 3) > bkt_update(0.5, True, 1)


def test_bkt_reaches_mastery_with_consistent_success():
    p = 0.1
    for _ in range(6):
        p = bkt_update(p, True, 2)
    assert p >= MASTERY_THRESHOLD


def test_adaptive_difficulty_matches_level():
    t = Catalog().topics["py_loops"]
    assert target_difficulty(0.1) == 1 and target_difficulty(0.9) == 3
    assert choose_question(t.questions, 0.1, {}).difficulty == 1
    assert choose_question(t.questions, 0.9, {}).difficulty == 3


def test_sm2_intervals_grow_and_reset():
    c = sm2(Card(), 5)
    assert c.interval == 1
    c = sm2(c, 5)
    assert c.interval == 6
    c = sm2(c, 5)
    assert c.interval > 6
    assert sm2(c, 1).interval == 1


# ---------- service ----------
def test_diagnostic_skips_known_topics(svc, learner):
    qs = svc.diagnostic_questions(learner)
    assert len(qs) == len(svc.topics_for(learner))
    known = {"py_variables", "py_conditionals", "sql_select"}
    answers = {q.id: (q.answer if q.topic_id in known else -1) for q in qs}
    svc.submit_diagnostic(learner, answers)
    status = svc.topic_status(learner)
    assert status["py_loops"] == "ready"            # prerequisites known → unlocked
    assert status["py_oop"] == "locked"
    assert svc.recommend(learner)[0].id in {"py_loops", "py_variables", "sql_select",
                                            "py_conditionals", "sql_sort", "sql_joins"}


def test_answer_updates_mastery_and_schedules_review(svc, learner):
    q = svc.next_question(learner, "py_variables")
    before = svc.mastery(learner)["py_variables"]
    r = svc.answer(learner, q.id, q.answer, seconds=5)
    assert r["correct"] and r["p_after"] > before
    assert date.fromisoformat(r["next_review"]) > date.today()
    wrong = (q.answer + 1) % len(q.options)
    r2 = svc.answer(learner, q.id, wrong)
    assert not r2["correct"] and r2["p_after"] < r["p_after"]


def test_mastery_unlocks_next_topic(svc, learner):
    assert svc.topic_status(learner)["py_conditionals"] == "locked"
    for _ in range(8):
        q = svc.next_question(learner, "py_variables")
        svc.answer(learner, q.id, q.answer, seconds=5)
    assert svc.topic_status(learner)["py_variables"] == "mastered"
    assert svc.topic_status(learner)["py_conditionals"] == "ready"


def test_daily_plan_respects_budget(svc, learner):
    plan = svc.daily_plan(learner)
    total = plan["review_minutes"] + sum(i["minutes"] for i in plan["topics"])
    assert plan["topics"] and total <= plan["budget"] + 1


def test_streak_counts_consecutive_days(svc, learner):
    today = date.today()
    q = svc.catalog.questions["pv1"]
    for d in (today, today - timedelta(days=1), today - timedelta(days=3)):
        svc.con.execute("INSERT INTO attempts(learner_id, question_id, topic_id, difficulty, correct,"
                        " mode, ts, day) VALUES (?,?,?,?,?,?,?,?)",
                        (learner, q.id, q.topic_id, 1, 1, "practice", d.isoformat(), d.isoformat()))
    assert svc.streak(learner) == 2


def test_offline_tutor_finds_relevant_lesson():
    tutor = Tutor(Catalog(), "groq", api_key="")
    ans = tutor.ask("What is the difference between WHERE and HAVING?")
    assert "Aggregates" in ans or "HAVING" in ans


def test_mastery_gate_needs_a_hard_question(svc, learner):
    """Lucky easy answers alone can't reach 'Mastered'."""
    easy = [q for q in svc.catalog.topics["py_variables"].questions if q.difficulty == 1][0]
    for _ in range(6):
        svc.answer(learner, easy.id, easy.answer, seconds=3)
    assert svc.mastery(learner)["py_variables"] < MASTERY_THRESHOLD
    assert svc.needs_hard_question(learner, "py_variables")
    hard = [q for q in svc.catalog.topics["py_variables"].questions if q.difficulty == 3][0]
    svc.answer(learner, hard.id, hard.answer, seconds=10)
    assert svc.mastery(learner)["py_variables"] >= MASTERY_THRESHOLD


def test_mastery_by_day_is_chronological(svc, learner):
    q = svc.next_question(learner, "py_variables")
    svc.answer(learner, q.id, q.answer)
    days = svc.mastery_by_day(learner)
    assert days and days == sorted(days, key=lambda d: d["day"])

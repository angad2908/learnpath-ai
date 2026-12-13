"""
LearningService: the brain of the platform. It ties the catalog, the learning models
and the database together into actions the UI (or an API) can call.
"""
import random
from collections import defaultdict
from datetime import date, timedelta

from . import db
from .content import Catalog
from .models import (MASTERY_THRESHOLD, UNLOCK_THRESHOLD, Card, answer_quality, bkt_update,
                     choose_question, mastery_label, sm2)

DEFAULT_P = 0.10          # prior mastery for a topic never tested
REVIEW_MINUTES = 1.5      # estimated time per review card

STYLES = {
    "Balanced": "Lesson, then example, then practice",
    "Practice-first": "Try questions first; the lesson opens when you need it",
    "Example-first": "See code examples before the explanation",
}


class LearningService:
    def __init__(self, con=None, catalog: Catalog | None = None, seed: int | None = None):
        self.con = con or db.connect()
        self.catalog = catalog or Catalog()
        self.rng = random.Random(seed)

    # ---------- onboarding ----------
    def onboard(self, name, goal, courses, minutes_per_day=30, style="Balanced") -> int:
        if not courses:
            raise ValueError("Pick at least one course")
        unknown = [c for c in courses if c not in self.catalog.courses]
        if unknown:
            raise ValueError(f"Unknown course(s): {unknown}")
        return db.create_learner(self.con, name.strip() or "Learner", goal, courses,
                                 minutes_per_day, style)

    def learner(self, lid) -> dict:
        l = db.get_learner(self.con, lid)
        if not l:
            raise KeyError(f"Learner {lid} not found")
        return l

    def topics_for(self, lid):
        return self.catalog.topological_order(self.learner(lid)["courses"])

    # ---------- diagnostic ----------
    def diagnostic_questions(self, lid):
        """One medium question per topic, in prerequisite order."""
        out = []
        for t in self.topics_for(lid):
            medium = [q for q in t.questions if q.difficulty == 2] or t.questions
            out.append(self.rng.choice(medium))
        return out

    def submit_diagnostic(self, lid, answers: dict[str, int]) -> dict[str, float]:
        """
        answers: question_id → chosen option. A correct answer puts the topic at
        'Proficient'. A wrong answer marks the topic and everything that depends
        on it as new, because you can't know a topic without its prerequisites.
        """
        result: dict[str, float] = {}
        for t in self.topics_for(lid):
            qid = next((q for q in answers if self.catalog.questions[q].topic_id == t.id), None)
            prereq_ok = all(result.get(p, DEFAULT_P) >= 0.5 for p in t.prereqs)
            if qid is None:
                p = DEFAULT_P
            else:
                q = self.catalog.questions[qid]
                correct = answers[qid] == q.answer
                p = (0.72 if prereq_ok else 0.45) if correct else 0.12
                db.log_attempt(self.con, lid, q, correct, None, "diagnostic", DEFAULT_P, p)
            result[t.id] = p
            db.set_mastery(self.con, lid, t.id, p)
        db.update_learner(self.con, lid, diagnostic_done=1)
        return result

    # ---------- mastery & path ----------
    def mastery(self, lid) -> dict[str, float]:
        stored = db.get_mastery(self.con, lid)
        return {t.id: stored.get(t.id, {}).get("p", DEFAULT_P) for t in self.topics_for(lid)}

    def topic_status(self, lid) -> dict[str, str]:
        m = self.mastery(lid)
        status = {}
        for t in self.topics_for(lid):
            if m[t.id] >= MASTERY_THRESHOLD:
                status[t.id] = "mastered"
            elif all(m.get(p, 0) >= UNLOCK_THRESHOLD for p in t.prereqs):
                status[t.id] = "ready"
            else:
                status[t.id] = "locked"
        return status

    def recommend(self, lid, k: int = 3):
        """Rank unlocked topics: biggest gap first, with a bonus for topics already in progress
        and for topics that unlock many others (high 'leverage')."""
        m, status = self.mastery(lid), self.topic_status(lid)
        topics = self.topics_for(lid)
        unlocks = defaultdict(int)
        for t in topics:
            for p in t.prereqs:
                unlocks[p] += 1
        scored = []
        for t in topics:
            if status[t.id] != "ready":
                continue
            gap = 1 - m[t.id]
            in_progress = 0.15 if 0.3 <= m[t.id] < MASTERY_THRESHOLD else 0
            leverage = 0.1 * unlocks[t.id]
            scored.append((gap + in_progress + leverage, t))
        scored.sort(key=lambda x: -x[0])
        return [t for _, t in scored[:k]]

    def daily_plan(self, lid) -> dict:
        """Today's plan within the learner's minutes budget: due reviews first, then new learning."""
        budget = self.learner(lid)["minutes_per_day"]
        due = db.due_cards(self.con, lid)
        review_min = min(len(due) * REVIEW_MINUTES, budget * 0.4)
        n_reviews = int(review_min // REVIEW_MINUTES) if due else 0
        left = budget - n_reviews * REVIEW_MINUTES
        items = []
        for t in self.recommend(lid, k=5):
            if left <= 0:
                break
            mins = min(t.minutes, left) if not items else t.minutes
            if items and mins > left:
                break
            items.append({"topic": t, "minutes": round(mins)})
            left -= mins
        return {"reviews": n_reviews, "review_minutes": round(n_reviews * REVIEW_MINUTES),
                "topics": items, "budget": budget}

    # ---------- practice ----------
    def next_question(self, lid, topic_id):
        t = self.catalog.topics[topic_id]
        return choose_question(t.questions, self.mastery(lid)[topic_id],
                               db.question_history(self.con, lid), self.rng)

    def answer(self, lid, question_id, choice: int, seconds: float | None = None,
               mode: str = "practice") -> dict:
        q = self.catalog.questions[question_id]
        correct = choice == q.answer
        p_before = self.mastery(lid)[q.topic_id]
        p_after = bkt_update(p_before, correct, q.difficulty)
        # Mastery gate: the model alone can be fooled by a few lucky answers, so 'Mastered'
        # also needs 3+ correct practice answers in the topic, including one hard question.
        if p_after >= MASTERY_THRESHOLD and not self._has_mastery_evidence(lid, q, correct):
            p_after = round(MASTERY_THRESHOLD - 0.01, 4)
        db.set_mastery(self.con, lid, q.topic_id, p_after, correct)
        db.log_attempt(self.con, lid, q, correct, seconds, mode, p_before, p_after)

        old = db.get_card(self.con, lid, q.id)
        card = Card(old["ease"], old["interval"], old["reps"],
                    date.fromisoformat(old["due"])) if old else Card()
        card = sm2(card, answer_quality(correct, seconds, q.difficulty))
        db.save_card(self.con, lid, q.id, q.topic_id, card)

        newly_mastered = p_before < MASTERY_THRESHOLD <= p_after
        return {"correct": correct, "answer": q.answer, "explain": q.explain,
                "p_before": p_before, "p_after": p_after, "label": mastery_label(p_after),
                "newly_mastered": newly_mastered, "next_review": card.due.isoformat()}

    def _has_mastery_evidence(self, lid, q, correct_now: bool) -> bool:
        rows = self.con.execute(
            "SELECT difficulty FROM attempts WHERE learner_id=? AND topic_id=? AND correct=1"
            " AND mode!='diagnostic'", (lid, q.topic_id)).fetchall()
        diffs = [r[0] for r in rows] + ([q.difficulty] if correct_now else [])
        return len(diffs) >= 3 and max(diffs, default=0) >= 3

    def review_queue(self, lid):
        return [self.catalog.questions[c["question_id"]] for c in db.due_cards(self.con, lid)
                if c["question_id"] in self.catalog.questions]

    # ---------- progress ----------
    def streak(self, lid, today: date | None = None) -> int:
        days = set(db.active_days(self.con, lid))
        today = today or date.today()
        d = today if today.isoformat() in days else today - timedelta(days=1)
        n = 0
        while d.isoformat() in days:
            n += 1
            d -= timedelta(days=1)
        return n

    def stats(self, lid) -> dict:
        att = [a for a in db.attempts(self.con, lid) if a["mode"] != "diagnostic"]
        m = self.mastery(lid)
        by_diff = defaultdict(lambda: [0, 0])
        for a in att:
            by_diff[a["difficulty"]][0] += a["correct"]
            by_diff[a["difficulty"]][1] += 1
        mastered = sum(p >= MASTERY_THRESHOLD for p in m.values())
        weak = sorted((t for t in self.topics_for(lid) if m[t.id] < 0.5
                       and self.topic_status(lid)[t.id] == "ready"), key=lambda t: m[t.id])
        return {
            "answered": len(att),
            "accuracy": round(100 * sum(a["correct"] for a in att) / len(att)) if att else 0,
            "mastered": mastered, "total_topics": len(m),
            "overall": round(100 * sum(m.values()) / len(m)) if m else 0,
            "accuracy_by_difficulty": {d: round(100 * c / n) for d, (c, n) in sorted(by_diff.items())},
            "streak": self.streak(lid),
            "weak_topics": weak[:3],
            "due_reviews": len(db.due_cards(self.con, lid)),
        }

    def mastery_by_day(self, lid) -> list[dict]:
        """Average mastery across all path topics at the end of each active day."""
        current = {t.id: DEFAULT_P for t in self.topics_for(lid)}
        out, last_day = [], None
        for a in sorted(db.attempts(self.con, lid), key=lambda a: (a["day"], a["id"])):
            if last_day and a["day"] != last_day:
                out.append({"day": last_day, "mastery": round(100 * sum(current.values()) / len(current))})
            if a["topic_id"] in current:
                current[a["topic_id"]] = a["p_after"]
            last_day = a["day"]
        if last_day:
            out.append({"day": last_day, "mastery": round(100 * sum(current.values()) / len(current))})
        return out

    def needs_hard_question(self, lid, topic_id) -> bool:
        """True when the model is confident but the mastery gate still needs a hard question."""
        p = self.mastery(lid)[topic_id]
        if p < MASTERY_THRESHOLD - 0.02 or p >= MASTERY_THRESHOLD:
            return False
        q = self.catalog.topics[topic_id].questions[0]
        return not self._has_mastery_evidence(lid, q, False)

    def mastery_timeline(self, lid) -> list[dict]:
        return [{"ts": a["ts"], "topic_id": a["topic_id"], "p": a["p_after"]}
                for a in db.attempts(self.con, lid)]

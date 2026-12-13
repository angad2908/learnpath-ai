"""
The learning science behind the platform:

1. Bayesian Knowledge Tracing (BKT): estimates the probability that a learner has
   mastered a topic and updates it after every answer, allowing for lucky guesses
   and careless slips.
2. Adaptive difficulty: picks the next question at the right challenge level.
3. SM-2 spaced repetition (the algorithm behind Anki): schedules reviews just
   before you are likely to forget.
"""
import random
from dataclasses import dataclass
from datetime import date, timedelta

MASTERY_THRESHOLD = 0.85
UNLOCK_THRESHOLD = 0.70


# ---------- 1. Bayesian Knowledge Tracing ----------
@dataclass(frozen=True)
class BKTParams:
    p_learn: float = 0.15     # chance of learning the skill from one practice step
    p_guess: float = 0.25     # 4-option MCQ: 1 in 4 chance of guessing right
    base_slip: float = 0.05   # careless mistake rate on easy questions


def bkt_update(p_known: float, correct: bool, difficulty: int = 2,
               params: BKTParams = BKTParams()) -> float:
    """Return the new probability of mastery after one answer."""
    slip = params.base_slip + 0.04 * (difficulty - 1)      # harder → more slips
    guess = params.p_guess * (1.15 - 0.15 * difficulty)     # harder → fewer lucky guesses
    if correct:
        evidence = p_known * (1 - slip)
        posterior = evidence / (evidence + (1 - p_known) * guess)
    else:
        evidence = p_known * slip
        posterior = evidence / (evidence + (1 - p_known) * (1 - guess))
    new_p = posterior + (1 - posterior) * params.p_learn
    return round(min(0.99, max(0.01, new_p)), 4)


def mastery_label(p: float) -> str:
    if p >= MASTERY_THRESHOLD:
        return "Mastered"
    if p >= 0.6:
        return "Proficient"
    if p >= 0.3:
        return "Learning"
    return "New"


# ---------- 2. Adaptive question selection ----------
def target_difficulty(p_known: float) -> int:
    if p_known < 0.4:
        return 1
    if p_known < 0.7:
        return 2
    return 3


def choose_question(questions: list, p_known: float, history: dict[str, list[bool]],
                    rng: random.Random | None = None):
    """
    Choose the question nearest the learner's level. Prefer questions they haven't
    seen, then ones they got wrong last time, and avoid questions they got right.
    history maps question_id to a list of past results (True = correct).
    """
    rng = rng or random.Random()
    target = target_difficulty(p_known)

    def score(q):
        past = history.get(q.id, [])
        novelty = 0 if not past else (1 if past[-1] is False else 3)
        return (abs(q.difficulty - target) + novelty, rng.random())

    return min(questions, key=score)


# ---------- 3. SM-2 spaced repetition ----------
@dataclass
class Card:
    ease: float = 2.5
    interval: int = 0          # days
    reps: int = 0
    due: date = date.today()


def sm2(card: Card, quality: int, today: date | None = None) -> Card:
    """quality: 0-5 (5 = perfect, 3 = correct with effort, <3 = forgot)."""
    today = today or date.today()
    if quality < 3:
        reps, interval = 0, 1
    else:
        reps = card.reps + 1
        interval = 1 if reps == 1 else 6 if reps == 2 else round(card.interval * card.ease)
    ease = max(1.3, card.ease + 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    return Card(round(ease, 2), interval, reps, today + timedelta(days=interval))


def answer_quality(correct: bool, seconds: float | None, difficulty: int) -> int:
    if not correct:
        return 1
    if seconds is not None and seconds < 15 * difficulty:
        return 5
    return 4

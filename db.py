"""SQLite storage: learner profiles, mastery, attempts, review cards and daily activity."""
import json
import sqlite3
from datetime import date, datetime
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "learnpath.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS learners (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    goal TEXT,
    courses TEXT NOT NULL,          -- JSON list of course ids
    minutes_per_day INTEGER NOT NULL DEFAULT 30,
    style TEXT NOT NULL DEFAULT 'Balanced',
    diagnostic_done INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mastery (
    learner_id INTEGER, topic_id TEXT, p REAL NOT NULL,
    attempts INTEGER DEFAULT 0, correct INTEGER DEFAULT 0, updated_at TEXT,
    PRIMARY KEY (learner_id, topic_id)
);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    learner_id INTEGER, question_id TEXT, topic_id TEXT, difficulty INTEGER,
    correct INTEGER, seconds REAL, mode TEXT, p_before REAL, p_after REAL, ts TEXT, day TEXT
);
CREATE TABLE IF NOT EXISTS cards (
    learner_id INTEGER, question_id TEXT, topic_id TEXT,
    ease REAL, interval INTEGER, reps INTEGER, due TEXT,
    PRIMARY KEY (learner_id, question_id)
);
CREATE INDEX IF NOT EXISTS idx_attempts ON attempts(learner_id, day);
"""


def connect(path=DB_PATH) -> sqlite3.Connection:
    con = sqlite3.connect(path, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ---- learners ----
def create_learner(con, name, goal, courses, minutes_per_day, style) -> int:
    cur = con.execute(
        "INSERT INTO learners(name, goal, courses, minutes_per_day, style, created_at)"
        " VALUES (?,?,?,?,?,?)",
        (name, goal, json.dumps(courses), minutes_per_day, style, now()))
    con.commit()
    return cur.lastrowid


def get_learner(con, learner_id) -> dict | None:
    r = con.execute("SELECT * FROM learners WHERE id=?", (learner_id,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["courses"] = json.loads(d["courses"])
    return d


def list_learners(con) -> list[dict]:
    return [dict(r) for r in con.execute("SELECT id, name FROM learners ORDER BY id")]


def update_learner(con, learner_id, **fields):
    if "courses" in fields:
        fields["courses"] = json.dumps(fields["courses"])
    sets = ", ".join(f"{k}=?" for k in fields)
    con.execute(f"UPDATE learners SET {sets} WHERE id=?", (*fields.values(), learner_id))
    con.commit()


# ---- mastery ----
def get_mastery(con, learner_id) -> dict[str, dict]:
    rows = con.execute("SELECT * FROM mastery WHERE learner_id=?", (learner_id,))
    return {r["topic_id"]: dict(r) for r in rows}


def set_mastery(con, learner_id, topic_id, p, correct: bool | None = None):
    con.execute("""
        INSERT INTO mastery(learner_id, topic_id, p, attempts, correct, updated_at)
        VALUES (?,?,?,?,?,?)
        ON CONFLICT(learner_id, topic_id) DO UPDATE SET
            p=excluded.p,
            attempts=attempts + excluded.attempts,
            correct=correct + excluded.correct,
            updated_at=excluded.updated_at""",
        (learner_id, topic_id, p, 0 if correct is None else 1, int(bool(correct)), now()))
    con.commit()


# ---- attempts ----
def log_attempt(con, learner_id, q, correct, seconds, mode, p_before, p_after):
    con.execute(
        "INSERT INTO attempts(learner_id, question_id, topic_id, difficulty, correct, seconds,"
        " mode, p_before, p_after, ts, day) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (learner_id, q.id, q.topic_id, q.difficulty, int(correct), seconds, mode,
         p_before, p_after, now(), date.today().isoformat()))
    con.commit()


def attempts(con, learner_id) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT * FROM attempts WHERE learner_id=? ORDER BY id", (learner_id,))]


def question_history(con, learner_id) -> dict[str, list[bool]]:
    hist: dict[str, list[bool]] = {}
    for r in con.execute("SELECT question_id, correct FROM attempts WHERE learner_id=? ORDER BY id",
                         (learner_id,)):
        hist.setdefault(r["question_id"], []).append(bool(r["correct"]))
    return hist


def active_days(con, learner_id) -> list[str]:
    return [r[0] for r in con.execute(
        "SELECT DISTINCT day FROM attempts WHERE learner_id=? ORDER BY day", (learner_id,))]


# ---- review cards ----
def get_card(con, learner_id, question_id) -> dict | None:
    r = con.execute("SELECT * FROM cards WHERE learner_id=? AND question_id=?",
                    (learner_id, question_id)).fetchone()
    return dict(r) if r else None


def save_card(con, learner_id, question_id, topic_id, card):
    con.execute("""
        INSERT INTO cards VALUES (?,?,?,?,?,?,?)
        ON CONFLICT(learner_id, question_id) DO UPDATE SET
            ease=excluded.ease, interval=excluded.interval, reps=excluded.reps, due=excluded.due""",
        (learner_id, question_id, topic_id, card.ease, card.interval, card.reps,
         card.due.isoformat()))
    con.commit()


def due_cards(con, learner_id, on: date | None = None) -> list[dict]:
    on = (on or date.today()).isoformat()
    return [dict(r) for r in con.execute(
        "SELECT * FROM cards WHERE learner_id=? AND due<=? ORDER BY due", (learner_id, on))]

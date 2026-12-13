"""
Creates a demo learner with a week of realistic practice history so you can explore
the dashboard straight away.

Run:  python demo_data.py
"""
import random
from datetime import date, datetime, timedelta

from learnpath import LearningService, db

svc = LearningService(db.connect(), seed=3)
rng = random.Random(3)
lid = svc.onboard("Demo Learner", "Crack the IBM technical interview", ["python", "sql"],
                  30, "Balanced")

qs = svc.diagnostic_questions(lid)
known = {"py_variables", "py_conditionals", "sql_select", "sql_sort"}
svc.submit_diagnostic(lid, {q.id: (q.answer if q.topic_id in known else -1) for q in qs})

start = date.today() - timedelta(days=7)
svc.con.execute("UPDATE attempts SET day=?, ts=? WHERE learner_id=? AND mode='diagnostic'",
                (start.isoformat(), start.isoformat() + "T18:00:00", lid))
svc.con.commit()

# A week of sessions: the learner follows the recommended path and gets better with practice
for days_ago in range(6, -1, -1):
    for _ in range(rng.randint(6, 9)):
        rec = svc.recommend(lid, 1)
        if not rec:
            break
        topic = rng.choice(rec)
        q = svc.next_question(lid, topic.id)
        skill = svc.mastery(lid)[topic.id]
        correct = rng.random() < 0.5 + 0.35 * skill
        choice = q.answer if correct else (q.answer + 1) % len(q.options)
        svc.answer(lid, q.id, choice, seconds=rng.uniform(8, 40))
    # move this session's attempts back to the right day
    d = date.today() - timedelta(days=days_ago)
    ts = datetime.combine(d, datetime.min.time()).replace(hour=19).isoformat()
    svc.con.execute("UPDATE attempts SET day=?, ts=? WHERE learner_id=? AND day=? AND mode!='diagnostic'",
                    (d.isoformat(), ts, lid, date.today().isoformat()))
svc.con.commit()

# make a few review cards due today
svc.con.execute("UPDATE cards SET due=? WHERE learner_id=? AND rowid IN "
                "(SELECT rowid FROM cards WHERE learner_id=? LIMIT 4)",
                (date.today().isoformat(), lid, lid))
svc.con.commit()

s = svc.stats(lid)
print(f"Created learner #{lid}: overall {s['overall']}%, {s['mastered']} topics mastered, "
      f"{s['answered']} answers, {s['streak']}-day streak, {s['due_reviews']} reviews due")

# 🎯 LearnPath AI: Personalized Learning Platform

![tests](https://github.com/<your-username>/learnpath-ai/actions/workflows/tests.yml/badge.svg)

An adaptive learning platform that builds a **different learning path for every learner**. It tests what you already know, skips it, unlocks topics in the right order, adjusts question difficulty to your level, and brings topics back for review just before you'd forget them.

Ships with two courses, **Python Programming** (8 topics) and **SQL for Data Analysis** (5 topics), with 52 questions at three difficulty levels. New courses are plain JSON files.

![Dashboard](images/dashboard.png)

## ✨ How it personalizes learning

| Step | What happens | How it works |
|---|---|---|
| 1. Onboarding | Learner sets goal, courses, minutes per day and learning style | Saved to the learner profile |
| 2. Diagnostic | One question per topic finds existing knowledge | Correct answers start topics at *Proficient*; gaps cascade to dependent topics |
| 3. Learning path | Topics unlock only when prerequisites reach 70% | Prerequisite graph (DAG) + topological sort |
| 4. Adaptive practice | Easy questions for beginners, hard ones as you improve | **Bayesian Knowledge Tracing** estimates mastery after every answer |
| 5. Mastery gate | "Mastered" needs model confidence **and** 3+ correct answers including a hard one | Stops lucky guesses from faking mastery |
| 6. Daily plan | Fits reviews + new topics into your daily minutes | Ranks topics by knowledge gap, in-progress bonus and how many topics they unlock |
| 7. Spaced repetition | Answered questions come back at growing intervals (1 → 6 → 15 days…) | **SM-2 algorithm** (as used by Anki) |
| 8. AI tutor | Ask questions in plain English | Groq/Gemini LLM grounded in lesson content, with an offline TF-IDF tutor fallback |

**Learning styles** change how lessons are shown: *Balanced* (lesson, then example, then practice), *Example-first*, or *Practice-first* (questions first, lesson on demand).

## 📸 Screenshots
| Adaptive practice | Progress analytics |
|---|---|
| ![Practice](images/adaptive_practice.png) | ![Progress](images/progress.png) |

| AI tutor | Onboarding |
|---|---|
| ![Tutor](images/tutor.png) | ![Onboarding](images/onboarding.png) |

## 🧠 The learning science

**Bayesian Knowledge Tracing.** After each answer, the probability that the learner knows the topic is updated with Bayes' rule, allowing for a *guess* (right without knowing) and a *slip* (wrong despite knowing):

```
P(known | correct) = P(known)·(1−slip) / [P(known)·(1−slip) + (1−P(known))·guess]
P(known)_next      = posterior + (1 − posterior) · P(learn)
```
Harder questions have a lower guess rate, so getting them right is stronger evidence.

**SM-2 spaced repetition.** Each question becomes a review card with an *ease factor*. Correct recall multiplies the interval by the ease, and a miss resets it to 1 day. Answer speed sets the recall quality (0–5).

## 🚀 Run it
```bash
git clone https://github.com/<your-username>/learnpath-ai.git
cd learnpath-ai
pip install -r requirements.txt

python demo_data.py      # optional: creates a demo learner with a week of history
streamlit run app.py     # → http://localhost:8501
pytest -q                # 14 tests
```
For the full AI tutor, copy `.env.example` to `.env` and add a free [Groq](https://console.groq.com) or [Gemini](https://aistudio.google.com) key, or paste it on the Tutor page. Without a key the offline tutor answers from the lessons.

**Docker:** `docker build -t learnpath . && docker run -p 8501:8501 learnpath`

## 📁 Project structure
```
learnpath-ai/
├── app.py                   # Streamlit UI: onboarding, diagnostic, dashboard, learn, review, progress, tutor
├── demo_data.py             # demo learner generator
├── learnpath/
│   ├── content.py           # course loader, prerequisite validation, topological sort
│   ├── models.py            # BKT, adaptive difficulty, SM-2
│   ├── service.py           # diagnostic, recommendations, daily plan, mastery gate, stats
│   ├── tutor.py             # LLM tutor + offline TF-IDF tutor
│   └── db.py                # SQLite: learners, mastery, attempts, review cards
├── data/courses/
│   ├── python.json
│   └── sql.json
├── tests/test_learnpath.py
├── Dockerfile
└── .github/workflows/tests.yml
```

## ➕ Add your own course
Drop a JSON file in `data/courses/` with topics, `prereqs`, a lesson, an example and questions (difficulty 1–3). The platform checks the prerequisite graph for missing topics and cycles when it starts.

## 🔮 Roadmap
- Item Response Theory to calibrate question difficulty from real learner data
- Teacher dashboard for a whole class
- LLM-generated practice questions, checked against the lesson
- Deploy on IBM Cloud Code Engine / Streamlit Community Cloud

## 👤 Author
**Angad Bhokare**, BE Artificial Intelligence & Data Science, D. Y. Patil College of Engineering, Akurdi, Pune

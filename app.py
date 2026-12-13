"""
LearnPath AI: personalized learning platform (Streamlit UI).

Run:  streamlit run app.py
"""
import os
import time

import altair as alt
import pandas as pd
import streamlit as st

from learnpath import STYLES, LearningService, db
from learnpath.models import MASTERY_THRESHOLD, mastery_label
from learnpath.tutor import PROVIDERS, Tutor

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

st.set_page_config(page_title="LearnPath AI", page_icon="🎯", layout="wide")


@st.cache_resource
def get_service():
    return LearningService(db.connect(os.getenv("DB_PATH", db.DB_PATH)))


svc = get_service()
cat = svc.catalog
STATUS_ICON = {"mastered": "✅", "ready": "🟢", "locked": "🔒"}


def pct(p):
    return f"{round(p * 100)}%"


# ======================= Onboarding =======================
def onboarding():
    st.title("🎯 LearnPath AI")
    st.subheader("A learning path built around you")
    left, right = st.columns([3, 2])
    with left.form("onboard"):
        name = st.text_input("Your name")
        goal = st.text_input("Your goal", placeholder="e.g. Crack the IBM technical interview")
        courses = st.multiselect("What do you want to learn?", list(cat.courses),
                                 default=list(cat.courses),
                                 format_func=lambda c: f"{cat.courses[c].icon} {cat.courses[c].title}")
        minutes = st.slider("Minutes per day", 10, 120, 30, step=5)
        style = st.radio("How do you like to learn?", list(STYLES),
                         captions=list(STYLES.values()))
        if st.form_submit_button("Build my learning path →", type="primary"):
            try:
                st.session_state.lid = svc.onboard(name, goal, courses, minutes, style)
                st.rerun()
            except ValueError as e:
                st.error(str(e))
    with right:
        existing = db.list_learners(svc.con)
        if existing:
            st.markdown("**Returning learner?**")
            pick = st.selectbox("Continue as", existing, format_func=lambda r: r["name"])
            if st.button("Continue"):
                st.session_state.lid = pick["id"]
                st.rerun()
        st.info("**How it works**\n\n1. A short diagnostic test finds what you already know\n"
                "2. Your path skips what you know and unlocks topics in the right order\n"
                "3. Questions adapt to your level as you practise\n"
                "4. Spaced repetition brings topics back just before you'd forget them")


# ======================= Diagnostic =======================
def diagnostic(lid):
    st.title("📋 Quick diagnostic")
    st.write("One question per topic. Don't guess: pick **\"I don't know yet\"** if unsure. "
             "This lets the platform skip what you already know.")
    if "diag_qs" not in st.session_state:
        st.session_state.diag_qs = svc.diagnostic_questions(lid)
    with st.form("diag"):
        answers = {}
        for i, q in enumerate(st.session_state.diag_qs, 1):
            topic = cat.topics[q.topic_id]
            choice = st.radio(f"**{i}. [{topic.title}]** {q.q}",
                              q.options + ["I don't know yet"], index=None, key=q.id)
            if choice is not None and choice != "I don't know yet":
                answers[q.id] = q.options.index(choice)
            elif choice == "I don't know yet":
                answers[q.id] = -1
        if st.form_submit_button("See my learning path →", type="primary"):
            svc.submit_diagnostic(lid, answers)
            del st.session_state["diag_qs"]
            st.balloons()
            st.rerun()


# ======================= Dashboard =======================
def path_graph(lid):
    m, status = svc.mastery(lid), svc.topic_status(lid)
    colors = {"mastered": "#2e7d32", "ready": "#1565c0", "locked": "#9e9e9e"}
    lines = ['digraph { rankdir=LR; bgcolor="transparent"; node [shape=box style="rounded,filled" '
             'fontname=Helvetica fontcolor=white fontsize=11];']
    for cid in svc.learner(lid)["courses"]:
        lines.append(f'subgraph cluster_{cid} {{ label="{cat.courses[cid].title}"; '
                     'fontname=Helvetica; color="#cccccc";')
        for t in cat.courses[cid].topics:
            lines.append(f'"{t.id}" [label="{t.title}\\n{pct(m[t.id])}" '
                         f'fillcolor="{colors[status[t.id]]}"];')
        lines.append("}")
    for t in svc.topics_for(lid):
        for p in t.prereqs:
            lines.append(f'"{p}" -> "{t.id}";')
    lines.append("}")
    return "\n".join(lines)


def dashboard(lid):
    l = svc.learner(lid)
    s = svc.stats(lid)
    st.title(f"👋 Hi {l['name']}")
    if l["goal"]:
        st.caption(f"Goal: {l['goal']} · {l['minutes_per_day']} min/day · {l['style']}")

    c = st.columns(5)
    c[0].metric("Overall mastery", f"{s['overall']}%")
    c[1].metric("Topics mastered", f"{s['mastered']}/{s['total_topics']}")
    c[2].metric("🔥 Streak", f"{s['streak']} day{'s' if s['streak'] != 1 else ''}")
    c[3].metric("Accuracy", f"{s['accuracy']}%" if s["answered"] else "–")
    c[4].metric("Reviews due", s["due_reviews"])

    st.subheader("📅 Today's plan")
    plan = svc.daily_plan(lid)
    if plan["reviews"]:
        with st.container(border=True):
            a, b = st.columns([4, 1])
            a.markdown(f"**🔁 Review {plan['reviews']} cards** · ~{plan['review_minutes']} min")
            if b.button("Start review", key="plan_rev"):
                st.session_state.goto = "🔁 Review"
                st.rerun()
    for item in plan["topics"]:
        t = item["topic"]
        with st.container(border=True):
            a, b = st.columns([4, 1])
            a.markdown(f"**{cat.courses[t.course_id].icon} {t.title}** · ~{item['minutes']} min · "
                       f"mastery {pct(svc.mastery(lid)[t.id])}")
            if b.button("Start", key=f"plan_{t.id}"):
                st.session_state.topic = t.id
                st.session_state.goto = "📖 Learn"
                st.rerun()
    if not plan["topics"] and not plan["reviews"]:
        st.success("🎉 You've mastered everything on your path! Add a new course in Settings.")

    if s["weak_topics"]:
        st.warning("**Focus areas:** " + ", ".join(t.title for t in s["weak_topics"]))

    st.subheader("🗺️ Your learning path")
    st.caption("✅ green = mastered · 🟢 blue = ready to learn · 🔒 grey = locked until prerequisites "
               "reach 70%")
    st.graphviz_chart(path_graph(lid), width="stretch")


# ======================= Learn =======================
def learn(lid):
    l = svc.learner(lid)
    status, m = svc.topic_status(lid), svc.mastery(lid)
    topics = svc.topics_for(lid)
    rec = svc.recommend(lid, 1)
    default = st.session_state.get("topic") or (rec[0].id if rec else topics[0].id)
    tid = st.selectbox("Topic", [t.id for t in topics], index=[t.id for t in topics].index(default),
                       format_func=lambda i: f"{STATUS_ICON[status[i]]} {cat.topics[i].title} "
                                             f"({pct(m[i])})")
    st.session_state.topic = tid
    t = cat.topics[tid]

    if status[tid] == "locked":
        missing = [cat.topics[p].title for p in t.prereqs if m[p] < 0.7]
        st.info(f"🔒 Unlock this by reaching 70% in: **{', '.join(missing)}**. "
                "You can still preview the lesson.")

    st.title(t.title)
    st.progress(m[tid], text=f"Mastery: {pct(m[tid])} · {mastery_label(m[tid])}")
    if svc.needs_hard_question(lid, tid):
        st.info("Almost there! Answer a ⭐⭐⭐ hard question correctly (with at least 3 correct "
                "answers in total) to reach **Mastered**.")

    def show_lesson():
        st.markdown(t.lesson)

    def show_example():
        st.code(t.example, language="sql" if t.course_id == "sql" else "python")

    if l["style"] == "Practice-first":
        with st.expander("📖 Lesson (open if you need help)"):
            show_lesson(); show_example()
    elif l["style"] == "Example-first":
        show_example(); show_lesson()
    else:
        show_lesson(); show_example()

    st.divider()
    st.subheader("🧠 Adaptive practice")
    st.caption("Questions get harder as your mastery grows.")
    practice_block(lid, tid, mode="practice")


def practice_block(lid, tid, mode):
    key = f"q_{mode}"
    if st.session_state.get(f"{key}_topic") != tid or key not in st.session_state:
        st.session_state[key] = svc.next_question(lid, tid)
        st.session_state[f"{key}_topic"] = tid
        st.session_state[f"{key}_start"] = time.time()
        st.session_state.pop(f"{key}_result", None)
    q = st.session_state[key]
    result = st.session_state.get(f"{key}_result")

    with st.container(border=True):
        st.markdown(f"{'⭐' * q.difficulty}  **{q.q}**")
        choice = st.radio("Answer", q.options, index=None, key=f"{key}_{q.id}",
                          label_visibility="collapsed", disabled=result is not None)
        if result is None:
            if st.button("Check answer", type="primary", disabled=choice is None, key=f"{key}_chk"):
                secs = time.time() - st.session_state[f"{key}_start"]
                st.session_state[f"{key}_result"] = svc.answer(lid, q.id, q.options.index(choice),
                                                               secs, mode)
                st.rerun()
        else:
            if result["correct"]:
                st.success(f"✅ Correct! {result['explain']}")
            else:
                st.error(f"❌ The answer is **{q.options[result['answer']]}**. {result['explain']}")
            delta = round((result["p_after"] - result["p_before"]) * 100)
            st.caption(f"Mastery {pct(result['p_before'])} → **{pct(result['p_after'])}** "
                       f"({'+' if delta >= 0 else ''}{delta}%) · next review {result['next_review']}")
            if result["newly_mastered"]:
                st.balloons()
                st.success(f"🏆 You mastered **{cat.topics[tid].title}**! New topics may be unlocked.")
            if st.button("Next question →", key=f"{key}_next"):
                if mode == "review":            # review() loads the next due card
                    st.session_state.pop("rev_qid", None)
                    st.session_state.pop(f"{key}_result", None)
                    st.rerun()
                st.session_state[key] = svc.next_question(lid, tid)
                st.session_state[f"{key}_start"] = time.time()
                st.session_state.pop(f"{key}_result", None)
                st.rerun()


# ======================= Review =======================
def review(lid):
    st.title("🔁 Spaced repetition review")
    queue = svc.review_queue(lid)
    if st.session_state.get("q_review_result") and st.session_state.get("rev_qid"):
        q = cat.questions[st.session_state.rev_qid]      # keep showing feedback for this card
    elif not queue:
        st.success("Nothing due today. Come back tomorrow, or keep learning new topics!")
        return
    else:
        q = queue[0]
    st.caption(f"{len(queue)} card(s) due. Reviewing just before you forget makes memory last.")
    st.markdown(f"**Topic:** {cat.topics[q.topic_id].title}")
    if st.session_state.get("rev_qid") != q.id:
        st.session_state.rev_qid = q.id
        st.session_state.q_review = q
        st.session_state.q_review_topic = q.topic_id
        st.session_state.q_review_start = time.time()
        st.session_state.pop("q_review_result", None)
    practice_block(lid, q.topic_id, mode="review")


# ======================= Progress =======================
def progress(lid):
    st.title("📊 Progress")
    s, m = svc.stats(lid), svc.mastery(lid)
    df = pd.DataFrame([{"Topic": cat.topics[t].title, "Mastery %": round(p * 100),
                        "Course": cat.courses[cat.topics[t].course_id].title,
                        "Level": mastery_label(p)} for t, p in m.items()])
    st.subheader("Mastery by topic (in learning-path order)")
    order = list(df["Topic"])
    chart = (alt.Chart(df).mark_bar(cornerRadiusEnd=4)
             .encode(x=alt.X("Mastery %:Q", scale=alt.Scale(domain=[0, 100])),
                     y=alt.Y("Topic:N", sort=order, title=None, axis=alt.Axis(labelLimit=220)),
                     color=alt.Color("Course:N", legend=alt.Legend(orient="bottom")),
                     tooltip=["Topic", "Mastery %", "Level"]))
    rule = alt.Chart(pd.DataFrame({"x": [MASTERY_THRESHOLD * 100]})).mark_rule(
        strokeDash=[4, 4], color="#2e7d32").encode(x=alt.X("x:Q", title="Mastery %"))
    st.altair_chart(chart + rule, width="stretch")
    st.caption("Dashed line = mastery threshold (85%)")

    daily = svc.mastery_by_day(lid)
    if daily:
        st.subheader("Overall mastery growth")
        ddf = pd.DataFrame(daily).rename(columns={"day": "Day", "mastery": "Overall mastery %"})
        st.line_chart(ddf, x="Day", y="Overall mastery %")

    if s["accuracy_by_difficulty"]:
        st.subheader("Accuracy by difficulty")
        names = {1: "1 Easy", 2: "2 Medium", 3: "3 Hard"}
        st.bar_chart(pd.DataFrame({"Difficulty": [names[d] for d in s["accuracy_by_difficulty"]],
                                   "Accuracy %": list(s["accuracy_by_difficulty"].values())}),
                     x="Difficulty", y="Accuracy %")
    st.dataframe(df, hide_index=True, width="stretch")


# ======================= Tutor =======================
def tutor_page(lid):
    st.title("🤖 AI Tutor")
    with st.expander("AI settings"):
        prov = st.selectbox("Provider", list(PROVIDERS))
        key = st.text_input("API key (optional, free from Groq or Google AI Studio)", type="password")
    tutor = Tutor(cat, prov, key or None)
    st.caption("Mode: " + ("🟢 AI tutor" if tutor.online else "⚪ Offline tutor (answers from your lessons)"))
    hist = st.session_state.setdefault("chat", [])
    for msg in hist:
        st.chat_message(msg["role"]).markdown(msg["content"])
    if prompt := st.chat_input("Ask anything, e.g. 'What's the difference between WHERE and HAVING?'"):
        st.chat_message("user").markdown(prompt)
        level = mastery_label(sum(svc.mastery(lid).values()) / len(svc.mastery(lid))).lower()
        answer = tutor.ask(prompt, hist, level)
        st.chat_message("assistant").markdown(answer)
        hist += [{"role": "user", "content": prompt}, {"role": "assistant", "content": answer}]


# ======================= Settings =======================
def settings(lid):
    st.title("⚙️ Settings")
    l = svc.learner(lid)
    with st.form("settings"):
        goal = st.text_input("Goal", l["goal"] or "")
        courses = st.multiselect("Courses", list(cat.courses), default=l["courses"],
                                 format_func=lambda c: cat.courses[c].title)
        minutes = st.slider("Minutes per day", 10, 120, l["minutes_per_day"], step=5)
        style = st.radio("Learning style", list(STYLES), index=list(STYLES).index(l["style"]))
        if st.form_submit_button("Save", type="primary") and courses:
            db.update_learner(svc.con, lid, goal=goal, courses=courses,
                              minutes_per_day=minutes, style=style)
            st.success("Saved. Your plan has been updated.")


# ======================= Router =======================
lid = st.session_state.get("lid")
if not lid:
    onboarding()
    st.stop()
if not svc.learner(lid)["diagnostic_done"]:
    diagnostic(lid)
    st.stop()

PAGES = {"🏠 Dashboard": dashboard, "📖 Learn": learn, "🔁 Review": review,
         "📊 Progress": progress, "🤖 AI Tutor": tutor_page, "⚙️ Settings": settings}
if "goto" in st.session_state:          # navigation requested by a button
    st.session_state.page = st.session_state.pop("goto")
with st.sidebar:
    st.title("🎯 LearnPath AI")
    page = st.radio("Go to", list(PAGES), key="page", label_visibility="collapsed")
    st.divider()
    st.caption(f"Signed in as **{svc.learner(lid)['name']}**")
    if st.button("Switch learner"):
        for k in list(st.session_state):
            del st.session_state[k]
        st.rerun()
PAGES[page](lid)

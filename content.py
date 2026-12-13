"""Loads courses from JSON and checks that the topic prerequisite graph is valid."""
import json
from dataclasses import dataclass, field
from pathlib import Path

COURSES_DIR = Path(__file__).resolve().parent.parent / "data" / "courses"


@dataclass
class Question:
    id: str
    topic_id: str
    difficulty: int            # 1 easy, 2 medium, 3 hard
    q: str
    options: list[str]
    answer: int
    explain: str


@dataclass
class Topic:
    id: str
    course_id: str
    title: str
    prereqs: list[str]
    minutes: int
    lesson: str
    example: str
    questions: list[Question] = field(default_factory=list)


@dataclass
class Course:
    id: str
    title: str
    icon: str
    description: str
    topics: list[Topic]


class Catalog:
    """All courses, topics and questions, indexed by id."""

    def __init__(self, courses_dir: Path = COURSES_DIR):
        self.courses: dict[str, Course] = {}
        self.topics: dict[str, Topic] = {}
        self.questions: dict[str, Question] = {}
        for path in sorted(Path(courses_dir).glob("*.json")):
            self._load(json.loads(path.read_text(encoding="utf-8")))
        self.validate()

    def _load(self, data: dict):
        topics = []
        for t in data["topics"]:
            qs = [Question(topic_id=t["id"], **q) for q in t["questions"]]
            topic = Topic(id=t["id"], course_id=data["id"], title=t["title"],
                          prereqs=t["prereqs"], minutes=t["minutes"], lesson=t["lesson"],
                          example=t["example"], questions=qs)
            topics.append(topic)
            self.topics[topic.id] = topic
            self.questions.update({q.id: q for q in qs})
        self.courses[data["id"]] = Course(data["id"], data["title"], data["icon"],
                                          data["description"], topics)

    def validate(self):
        for t in self.topics.values():
            for p in t.prereqs:
                if p not in self.topics:
                    raise ValueError(f"{t.id}: unknown prerequisite {p}")
            for q in t.questions:
                if not 0 <= q.answer < len(q.options):
                    raise ValueError(f"{q.id}: answer index out of range")
        self.topological_order()  # raises if there is a cycle

    def topological_order(self, course_ids: list[str] | None = None) -> list[Topic]:
        """Topics ordered so every prerequisite comes before the topics that need it."""
        wanted = [t for t in self.topics.values()
                  if course_ids is None or t.course_id in course_ids]
        order, state = [], {}

        def visit(t: Topic):
            if state.get(t.id) == "done":
                return
            if state.get(t.id) == "visiting":
                raise ValueError(f"Prerequisite cycle at {t.id}")
            state[t.id] = "visiting"
            for p in t.prereqs:
                visit(self.topics[p])
            state[t.id] = "done"
            order.append(t)

        for t in wanted:
            visit(t)
        return [t for t in order if course_ids is None or t.course_id in course_ids]

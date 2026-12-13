"""
AI tutor. Uses a free LLM (Groq or Gemini, OpenAI-compatible API) when a key is set,
and is grounded in the lesson content. Without a key it falls back to an offline
tutor that finds the most relevant lesson sentences by keyword overlap.
"""
import math
import os
import re

import requests

PROVIDERS = {
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "llama-3.3-70b-versatile"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY",
               "gemini-2.5-flash"),
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY", "gpt-4o-mini"),
}
STOP = set("a an the is are was what how why do does to of in on for and or it this that "
           "i me my you your can with be as by from".split())


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z_]+", text.lower()) if w not in STOP and len(w) > 1}


class Tutor:
    def __init__(self, catalog, provider: str | None = None, api_key: str | None = None):
        self.catalog = catalog
        self.provider = (provider or os.getenv("LLM_PROVIDER", "groq")).lower()
        base, key_env, model = PROVIDERS.get(self.provider, PROVIDERS["groq"])
        self.base_url, self.model = base, os.getenv("LLM_MODEL") or model
        self.api_key = api_key or os.getenv(key_env)
        # IDF weights: words found in few topics (e.g. "having") matter more than common ones
        self._docs = {t.id: _words(t.title + " " + t.lesson + " " + t.example)
                      for t in catalog.topics.values()}
        n = len(self._docs)
        vocab = set().union(*self._docs.values()) if self._docs else set()
        self._idf = {w: math.log(1 + n / sum(w in d for d in self._docs.values())) for w in vocab}

    @property
    def online(self) -> bool:
        return bool(self.api_key)

    def relevant_topics(self, question: str, k: int = 2):
        qw = _words(question)
        scored = []
        for t in self.catalog.topics.values():
            title = _words(t.title)
            s = sum(self._idf[w] * (2 if w in title else 1) for w in qw & self._docs[t.id])
            scored.append((s, t))
        scored.sort(key=lambda x: -x[0])
        if not scored or scored[0][0] == 0:
            return []
        best = scored[0][0]
        return [t for s, t in scored[:k] if s >= 0.5 * best]

    def offline_answer(self, question: str) -> str:
        topics = self.relevant_topics(question)
        if not topics:
            return ("I couldn't find that in your courses yet. Try asking about a topic "
                    "from your learning path, e.g. 'What is a LEFT JOIN?' or 'How do loops work?'")
        qw = _words(question)
        parts = []
        for t in topics:
            sents = re.split(r"(?<=[.!?])\s+", t.lesson)
            best = sorted(sents, key=lambda s: -sum(self._idf.get(w, 0) for w in qw & _words(s)))[:2]
            parts.append(f"**{t.title}**\n\n{' '.join(best)}\n\n```\n{t.example}\n```")
        return "\n\n".join(parts) + ("\n\n_Offline tutor. Add a free Groq/Gemini key for a "
                                     "full AI conversation._")

    def ask(self, question: str, history: list[dict] | None = None,
            learner_level: str = "beginner") -> str:
        if not self.online:
            return self.offline_answer(question)
        context = "\n\n".join(f"Topic: {t.title}\n{t.lesson}\nExample:\n{t.example}"
                              for t in self.relevant_topics(question, 3))
        system = (f"You are a patient tutor for a {learner_level} engineering student. "
                  "Explain simply, use a short code example when helpful, and end with one "
                  "quick check-your-understanding question. Use this course material:\n\n"
                  + context)
        messages = [{"role": "system", "content": system}, *(history or [])[-6:],
                    {"role": "user", "content": question}]
        try:
            r = requests.post(f"{self.base_url}/chat/completions",
                              headers={"Authorization": f"Bearer {self.api_key}"},
                              json={"model": self.model, "messages": messages,
                                    "temperature": 0.4}, timeout=45)
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]
        except Exception as e:  # network/rate-limit → never leave the learner stuck
            return self.offline_answer(question) + f"\n\n_(AI unavailable: {e})_"

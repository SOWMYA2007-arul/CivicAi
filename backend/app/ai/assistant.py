"""AI Department Communication Assistant (Retrieval-Augmented Generation).

Answers citizen questions such as "Why is my complaint delayed?" or
"Rendu vaaram aachu, eppo sari pannuvanga?" using ONLY:
  (a) the complaint's own database records (status history, officer
      updates, assignments, escalations), and
  (b) a small general-process knowledge base (config/knowledge_base.json).

Pipeline: intent detection -> retrieval (TF-IDF over record + KB documents,
plus intent-specific required documents) -> grounded answer composed from the
retrieved facts -> optional LLM rewrite in simple language, accepted only if
it introduces no new numbers/dates (hallucination guard).

The assistant never makes up department responses, actions or dates. If the
department has not provided something, the answer says so.
"""
from __future__ import annotations

import json
import re
from datetime import datetime

from app.ai import llm
from app.ai.normalizer import normalize
from app.config import load_json_config

INTENT_KEYWORDS = {
    "delay": ["why", "delay", "delayed", "late", "slow", "still not", "yen", "yaen", "en", "ஏன்", "தாமதம்", "thamadham", "taamadham"],
    "eta": ["when", "expected", "how long", "date", "eppo", "eppodhu", "eppa", "evlo naal", "எப்போது", "எப்பொழுது", "time"],
    "action": ["action", "done", "taken", "progress", "update", "status", "what happened", "enna", "என்ன", "nadavadikkai", "நடவடிக்கை"],
    "department": ["department", "which", "who", "responsible", "yaaru", "yaar", "எந்த", "துறை", "officer"],
}


def detect_intent(question: str) -> str:
    q = f" {question.lower()} "
    norm = f" {normalize(question).text} "
    scores = {}
    for intent, kws in INTENT_KEYWORDS.items():
        scores[intent] = sum(1 for k in kws if f" {k} " in q or f" {k} " in norm or (len(k) > 3 and k in q))
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "status"


def _fmt(dt) -> str:
    if not dt:
        return "not available"
    if isinstance(dt, str):
        dt = datetime.fromisoformat(dt)
    return dt.strftime("%d %b %Y")


def build_documents(record: dict) -> list[dict]:
    docs = [{
        "id": "complaint", "kind": "record",
        "text": f"Complaint {record['public_id']} about {record['category_name']} is handled by the "
                f"{record['department_name']}. Current status is {record['status']}. Priority is {record['priority']}. "
                f"Submitted on {_fmt(record['created_at'])}.",
    }]
    for i, u in enumerate(record.get("updates", [])):
        txt = f"Department update ({u['update_type']}) on {_fmt(u['created_at'])}: {u['message']}"
        if u.get("expected_completion_date"):
            txt += f" Expected completion date: {_fmt(u['expected_completion_date'])}."
        docs.append({"id": f"update_{i}", "kind": "update", "text": txt, "data": u})
    for i, e in enumerate(record.get("escalations", [])):
        docs.append({"id": f"escalation_{i}", "kind": "escalation",
                     "text": f"Escalated to level {e['level']} on {_fmt(e['created_at'])}: {e['reason']}", "data": e})
    for kb in load_json_config("knowledge_base.json")["documents"]:
        if kb["department"] in (None, record.get("department_code")):
            docs.append({"id": kb["id"], "kind": "knowledge", "title": kb["title"], "text": kb["text"]})
    return docs


def retrieve(query: str, docs: list[dict], k: int = 4, min_score: float = 0.05) -> list[dict]:
    from sklearn.feature_extraction.text import TfidfVectorizer

    texts = [d["text"] for d in docs]
    vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True).fit(texts + [query])
    sims = (vec.transform([query]) @ vec.transform(texts).T).toarray()[0]
    ranked = sorted(zip(sims, docs), key=lambda x: -x[0])
    return [d for s, d in ranked[:k] if s > min_score]


def _latest(updates: list[dict], types: tuple[str, ...]) -> dict | None:
    for u in reversed(updates):
        if u["update_type"] in types:
            return u
    return None


def compose_answer(intent: str, record: dict, retrieved: list[dict]) -> tuple[str, list[str]]:
    updates = record.get("updates", [])
    used: list[str] = ["complaint"]
    pid, dept, status = record["public_id"], record["department_name"], record["status"].replace("_", " ")
    kb_hint = next((d for d in retrieved if d["kind"] == "knowledge"), None)

    if intent == "department":
        ans = f"Your complaint {pid} ({record['category_name']}) is handled by the {dept}."
        if record.get("assigned_officer"):
            ans += f" It is assigned to the {record['assigned_officer']}."
        return ans, used

    if intent == "eta":
        u = _latest(updates, ("expected_date", "progress", "delay", "acknowledged"))
        with_date = next((x for x in reversed(updates) if x.get("expected_completion_date")), None)
        if with_date:
            used.append(f"update_{updates.index(with_date)}")
            return (f"The {dept} has given an expected completion date of {_fmt(with_date['expected_completion_date'])} "
                    f"(update on {_fmt(with_date['created_at'])}: \"{with_date['message']}\"). This date comes from the "
                    "department and may change."), used
        ans = f"The {dept} has not provided an expected completion date yet. Current status: {status}."
        if u:
            used.append(f"update_{updates.index(u)}")
            ans += f" Latest update ({_fmt(u['created_at'])}): \"{u['message'].strip()}\""
        return ans, used

    if intent == "delay":
        u = _latest(updates, ("delay",)) or _latest(updates, ("progress", "expected_date"))
        if u:
            used.append(f"update_{updates.index(u)}")
            ans = f"The {dept} explained on {_fmt(u['created_at'])}: \"{u['message'].strip().rstrip('.')}\"."
            if u.get("simplified_message") and u.get("simplified_source") == "llm":
                ans += f" In simple words: {u['simplified_message']}"
            elif kb_hint:
                used.append(kb_hint["id"])
                ans += f" General background: {kb_hint['text']}"
        else:
            ans = f"The {dept} has not recorded a reason for the delay yet. Current status: {status}."
        if record.get("escalations"):
            e = record["escalations"][-1]
            used.append(f"escalation_{len(record['escalations']) - 1}")
            ans += f" Your complaint was escalated (level {e['level']}) on {_fmt(e['created_at'])} because: {e['reason']}."
        elif record.get("is_overdue"):
            ans += " The complaint has passed its deadline and is marked overdue."
        return ans, used

    if intent == "action":
        if not updates:
            return f"No action has been recorded by the {dept} yet. Current status: {status}.", used
        lines = []
        for u in updates[-3:]:
            used.append(f"update_{updates.index(u)}")
            lines.append(f"{_fmt(u['created_at'])}: {u['message']}")
        return f"Actions recorded by the {dept}: " + " | ".join(lines) + f". Current status: {status}.", used

    # general status
    u = updates[-1] if updates else None
    ans = f"Complaint {pid} is currently '{status}' with the {dept}."
    if u:
        used.append(f"update_{len(updates) - 1}")
        ans += f" Latest update ({_fmt(u['created_at'])}): \"{u['message']}\""
    else:
        ans += " No department update has been recorded yet."
    return ans, used


def _numbers(s: str) -> set[str]:
    return set(re.findall(r"\d+", s))


def answer_question(question: str, record: dict, language: str = "en", use_llm: bool = True) -> dict:
    intent = detect_intent(question)
    docs = build_documents(record)
    retrieved = retrieve(f"{normalize(question).text} {question} {intent}", docs)
    draft, used = compose_answer(intent, record, retrieved)
    sources = [d for d in docs if d["id"] in used]
    result = {"answer": draft, "intent": intent, "method": "retrieval+template",
              "sources": [{"id": d["id"], "kind": d["kind"], "text": d["text"]} for d in sources]}

    if use_llm and llm.llm_available():
        lang_name = {"ta": "Tamil", "mixed": "Tamil", "tanglish": "simple English"}.get(language, "simple English")
        system = ("You explain municipal complaint updates to citizens. Rewrite the DRAFT answer in "
                  f"{lang_name}, short and polite. Do NOT add any fact, date, number or promise that is not in the "
                  "DRAFT. Reply as JSON {\"answer\": \"...\"}.")
        out = llm.generate_json(f"Citizen question: {question}\nDRAFT: {draft}", system)
        text = (out or {}).get("answer", "") if isinstance(out, dict) else ""
        if text and _numbers(text) <= _numbers(draft) and len(text) < 900:
            result.update(answer=text, method="retrieval+llm", draft=draft)
    return result


JARGON = {
    "material": "the repair materials",
    "sanction": "official approval",
    "estimate": "a cost estimate",
    "tender": "the contract process",
    "desilting": "cleaning out the drain",
    "eb": "the electricity board",
    "tneb": "the electricity board",
    "inspection": "a site visit",
    "procurement": "buying the required items",
}


def simplify_update(message: str, department_name: str, department_code: str | None, use_llm: bool = True) -> dict:
    """Explain an officer's update to the citizen in simple language (never adds facts)."""
    kb_docs = [d for d in load_json_config("knowledge_base.json")["documents"] if d["department"] in (None, department_code)]
    kb_docs_wrapped = [{"id": d["id"], "kind": "knowledge", "text": d["text"]} for d in kb_docs]
    hits = retrieve(message, kb_docs_wrapped, k=1, min_score=0.15) if kb_docs_wrapped else []
    words = {w.strip(".,").lower() for w in message.split()}
    terms = [f"'{w}' means {JARGON[w]}" for w in words if w in JARGON]
    simple = f"The {department_name} says: \"{message.strip().rstrip('.')}\"."
    if terms:
        simple += " (" + "; ".join(terms) + ".)"
    if hits:
        simple += f" Background: {hits[0]['text']}"
    result = {"text": simple, "source": "template", "kb": [h["id"] for h in hits]}
    if use_llm and llm.llm_available():
        system = ("Explain a government officer's update to a citizen in one or two simple English sentences. "
                  "Do not add any new facts, dates, numbers or promises. Reply as JSON {\"text\": \"...\"}.")
        out = llm.generate_json(json.dumps({"officer_update": message, "department": department_name}), system)
        text = (out or {}).get("text", "") if isinstance(out, dict) else ""
        if text and _numbers(text) <= _numbers(message) and len(text) < 500:
            result = {"text": text, "source": "llm", "kb": result["kb"]}
    return result

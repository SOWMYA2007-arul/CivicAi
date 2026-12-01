"""Formal complaint generation.

Converts the structured complaint (extracted entities, category, department)
into an official complaint text.

Two paths:
1. LLM (local Ollama) with structured JSON output, constrained by a prompt
   that lists ONLY the extracted facts, followed by a hallucination guard
   that rejects any output containing numbers/dates not present in the facts.
2. Deterministic template (always available, used as fallback).

Rule: never invent missing details. If no street is known the text says
"the specified locality" or refers to the shared GPS location.
"""
from __future__ import annotations

import json
import re

from app.ai import llm

ISSUE_PHRASES = {
    "garbage": ("Uncollected garbage has", "Uncollected garbage has"),
    "road_damage": ("Road damage (pothole / broken road surface) has", "Road damage at multiple spots has"),
    "streetlight": ("A non-functioning streetlight has", "Multiple non-functioning streetlights have"),
    "water_leakage": ("Water leakage has", "Water leakage has"),
    "drainage": ("A drainage blockage / sewage overflow has", "A drainage blockage / sewage overflow has"),
    "fallen_tree": ("A fallen tree has", "Multiple fallen trees have"),
    "stray_animals": ("A stray animal related problem has", "A stray animal related problem has"),
    "public_infrastructure": ("Damage to public infrastructure has", "Damage to public infrastructure has"),
    "other": ("A civic issue has", "A civic issue has"),
}


def build_facts(category: str, category_name: str, department_name: str, entities: dict,
                gps: dict | None, priority: dict | None, original_text: str) -> dict:
    return {
        "category": category,
        "category_name": category_name,
        "department": department_name,
        "street": (entities.get("street") or {}).get("text"),
        "landmark": (entities.get("landmark") or {}).get("text"),
        "locality": (entities.get("locality") or {}).get("text"),
        "gps": {"lat": round(gps["lat"], 5), "lng": round(gps["lng"], 5)} if gps else None,
        "duration": (entities.get("duration") or {}).get("text"),
        "count_indicator": entities.get("count_indicator"),
        "safety_notes": [h["reason"] for h in (priority or {}).get("rule_hits", []) if h["level"] == "emergency"],
        "citizen_words": original_text,
    }


def _location_phrase(f: dict) -> str:
    parts = []
    if f.get("street"):
        parts.append(f"on {f['street']}")
    if f.get("landmark"):
        parts.append(f"near {f['landmark']}")
    if f.get("locality"):
        parts.append(f"in {f['locality']}")
    if parts:
        return " ".join(parts)
    if f.get("gps"):
        return f"at the GPS location shared by the citizen ({f['gps']['lat']}, {f['gps']['lng']})"
    return "in the specified locality"


def _duration_phrase(f: dict) -> str:
    d = f.get("duration")
    if not d:
        return ""
    if d.startswith("since"):
        return f" {d}"
    return f" for the past {d}"


def template_complaint(f: dict) -> str:
    single, multi = ISSUE_PHRASES.get(f["category"], ISSUE_PHRASES["other"])
    opener = multi if f.get("count_indicator") else single
    if f.get("safety_notes"):
        opener = f"A public safety hazard related to {f['category_name'].lower()} has"
    text = f"{opener} been reported {_location_phrase(f)}{_duration_phrase(f)}."
    if f.get("safety_notes"):
        text += f" Safety concern reported: {'; '.join(f['safety_notes'])}."
    text += f" The issue requires inspection and appropriate action by the {f['department']}."
    return text


def _numbers(s: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", s))


def _validate_llm(text: str, f: dict) -> bool:
    if not text or len(text) > 700:
        return False
    allowed = _numbers(json.dumps(f, ensure_ascii=False))
    if not _numbers(text) <= allowed:
        return False  # hallucinated number / date
    if f["department"].lower() not in text.lower():
        return False
    banned = ("will be resolved", "has been resolved", "emergency services", "police", "within")
    return not any(b in text.lower() for b in banned)


SYSTEM = (
    "You write formal municipal complaint text in English. Use ONLY the facts provided. "
    "Never add street names, landmarks, dates, durations, numbers or actions that are not in the facts. "
    "If a fact is null, do not mention it. Do not promise any resolution. Reply as JSON: {\"complaint\": \"...\"}"
)


def generate_formal_complaint(facts: dict, use_llm: bool = True) -> dict:
    template = template_complaint(facts)
    if use_llm and llm.llm_available():
        prompt = (
            "Facts (JSON):\n" + json.dumps({k: v for k, v in facts.items()}, ensure_ascii=False, indent=1)
            + "\n\nWrite 2-3 formal sentences describing the complaint and ending with the department "
            "responsible. Example style: 'Water leakage has been reported in the specified locality for the past "
            "two days. The issue requires inspection and appropriate action by the Water Supply Department.'"
        )
        out = llm.generate_json(prompt, SYSTEM)
        text = (out or {}).get("complaint", "").strip() if isinstance(out, dict) else ""
        if _validate_llm(text, facts):
            return {"text": text, "source": "llm", "template_text": template}
        return {"text": template, "source": "template", "note": "LLM output rejected by hallucination guard" if text else "LLM unavailable"}
    return {"text": template, "source": "template"}

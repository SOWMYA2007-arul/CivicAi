"""Context-aware clarification engine (slot filling dialogue manager).

The engine keeps a STATE for the complaint being created and, after every
citizen input (text, voice transcript, photo, GPS), decides:

  * which essential slots are still missing      -> ask ONLY about those
  * whether evidence conflicts (photo vs text category, GPS vs typed area)
                                                 -> ask the citizen to confirm
  * when everything essential is known           -> show a summary and ask to submit

Essential slots: problem description, category (confident or confirmed),
location (GPS, street, specific landmark or known locality).
Information already given is remembered and never asked again.

The state is a plain JSON-serialisable dict stored in chat_sessions.state.
"""
from __future__ import annotations

import re

from app.ai.classifier import keyword_baseline
from app.ai.language import detect_language, reply_language
from app.ai.ner import extract_entities
from app.ai.normalizer import normalize
from app.ai.pipeline import analyze_text
from app.ai.similarity import haversine_m

CATEGORY_CONFIDENCE_OK = 0.45
LOCATION_CONFLICT_M = 3000

YES = {"yes", "y", "ok", "okay", "aama", "aamam", "ama", "sari", "correct", "confirm", "ஆம்", "ஆமாம்", "சரி", "haan"}
NO = {"no", "n", "illa", "illai", "venam", "இல்லை", "wrong", "nope"}

Q = {
    "description": {
        "en": "Please describe the problem you want to report.",
        "ta": "நீங்கள் புகார் அளிக்க விரும்பும் பிரச்சனையை விவரிக்கவும்.",
        "tanglish": "Enna problem nu konjam sollunga.",
    },
    "location": {
        "en": "Could you provide your street name or a nearby landmark?",
        "ta": "உங்கள் தெருவின் பெயர் அல்லது அருகிலுள்ள அடையாளத்தைக் கூற முடியுமா?",
        "tanglish": "Unga street name illa pakkathula irukura landmark sollunga?",
    },
    "location_specific": {
        "en": "Which street or area is the {landmark} in?",
        "ta": "அந்த {landmark} எந்த தெரு அல்லது பகுதியில் உள்ளது?",
        "tanglish": "Andha {landmark} endha street / area la irukku?",
    },
    "category_confirm": {
        "en": "I want to make sure I route this correctly. Is this about {options}?",
        "ta": "சரியான துறைக்கு அனுப்ப, இது {options} தொடர்பானதா?",
        "tanglish": "Correct department ku anuppa, idhu {options} pathi ah?",
    },
    "conflict_category": {
        "en": "Your photo looks like {photo_cat}, but your description sounds like {text_cat}. Which one is correct?",
        "ta": "உங்கள் புகைப்படம் {photo_cat} போல் தெரிகிறது, ஆனால் விவரம் {text_cat} பற்றியது. எது சரி?",
        "tanglish": "Photo {photo_cat} maari irukku, aana neenga sonnadhu {text_cat}. Edhu correct?",
    },
    "conflict_location": {
        "en": "Your GPS location is about {km} km from {locality}, which you mentioned. Which location should I use?",
        "ta": "உங்கள் GPS இடம் நீங்கள் குறிப்பிட்ட {locality} இலிருந்து சுமார் {km} கி.மீ தொலைவில் உள்ளது. எந்த இடத்தைப் பயன்படுத்த வேண்டும்?",
        "tanglish": "Unga GPS location neenga sonna {locality} la irundhu {km} km dhooram la irukku. Edha use pannanum?",
    },
    "confirm_submit": {
        "en": "Here is what I understood:\n{summary}\nShall I submit this complaint?",
        "ta": "நான் புரிந்துகொண்டது:\n{summary}\nஇந்த புகாரை சமர்ப்பிக்கலாமா?",
        "tanglish": "Naan purinjukittadhu:\n{summary}\nIndha complaint ah submit pannalaama?",
    },
}


def new_state() -> dict:
    return {
        "description_texts": [], "location_answers": [], "transcripts": [],
        "language": None, "analysis": None,
        "category": None, "category_confidence": 0.0, "category_confirmed": False, "category_options": [],
        "entities": {"street": None, "landmark": None, "locality": None, "duration": None, "count_indicator": None},
        "gps": None, "manual_location": None, "use_gps": True,
        "photo_media_ids": [], "audio_media_ids": [], "photo_category": None,
        "pending": "description", "resolved_conflicts": [], "ready": False,
    }


def _lang(state: dict) -> str:
    return reply_language(state.get("language") or "en")


def _say(key: str, state: dict, **kw) -> str:
    return Q[key][_lang(state)].format(**kw)


def _merge_entities(state: dict, ents: dict, overwrite: bool = False) -> None:
    for k in ("street", "landmark", "locality", "duration", "count_indicator"):
        if ents.get(k) and (overwrite or not state["entities"].get(k)):
            state["entities"][k] = ents[k]


def _reanalyze(state: dict) -> None:
    text = " ".join(state["description_texts"]).strip()
    if not text:
        return
    a = analyze_text(text)
    state["analysis"] = {
        "language": a["language"], "normalized": a["normalized"]["text"],
        "classification": a["classification"], "priority": a["priority"],
    }
    if not state["language"] or state["language"] == "unknown":
        state["language"] = a["language"]["language"]
    if not state["category_confirmed"]:
        state["category"] = a["classification"]["category"]
        state["category_confidence"] = a["classification"]["confidence"]
        state["category_options"] = list(a["classification"]["probs"].keys())[:3]
    _merge_entities(state, a["entities"])


def _match_category_reply(text: str, valid: list[str]) -> str | None:
    low = text.lower().strip()
    for code in valid:
        if code.replace("_", " ") in low or code in low:
            return code
    kb = keyword_baseline(normalize(text).text)
    return kb["category"] if kb["category"] in valid and kb["confidence"] >= 0.5 else None


def _first_word(text: str) -> str:
    m = re.match(r"\s*([^\s,.!?]+)", text.lower())
    return m.group(1) if m else ""


def has_location(state: dict) -> bool:
    e = state["entities"]
    if state.get("gps") and state.get("use_gps", True):
        return True
    if e.get("street") or e.get("locality") or state.get("manual_location"):
        return True
    return bool(e.get("landmark") and not e["landmark"].get("generic"))


def handle_text(state: dict, text: str, valid_categories: list[str], source: str = "text") -> dict:
    """Update state with a citizen message. Returns the updated state."""
    text = (text or "").strip()
    if not text:
        return state
    if not state["language"]:
        state["language"] = detect_language(text)["language"]
    pending = state.get("pending")
    word = _first_word(text)

    if pending in ("category_confirm", "conflict_category"):
        chosen = _match_category_reply(text, valid_categories)
        if word in YES and state.get("category"):
            state["category_confirmed"] = True
        elif chosen:
            state["category"], state["category_confirmed"] = chosen, True
        elif word in NO:
            state["category_confirmed"] = False
            state["category_options"] = [c for c in valid_categories if c != state.get("category")][:4]
            state["category"] = None
        else:
            state["description_texts"].append(text)
            _reanalyze(state)
        if pending == "conflict_category":
            state["resolved_conflicts"].append("category")
        return state

    if pending == "conflict_location":
        low = text.lower()
        if "gps" in low or word in {"1", "first"}:
            state["use_gps"] = True
        else:
            state["use_gps"] = False
        state["resolved_conflicts"].append("location")
        return state

    if pending in ("location", "location_specific"):
        state["location_answers"].append(text)
        ents = extract_entities(text, normalize(text).text)
        found = any(ents.get(k) for k in ("street", "landmark", "locality"))
        if found:
            _merge_entities(state, ents, overwrite=pending == "location")
            if pending == "location_specific" and not (ents.get("street") or ents.get("locality")):
                state["manual_location"] = text
        elif len(text.split()) <= 10:
            # Short direct answer such as "Saravana Stores" - keep the citizen's exact words.
            state["manual_location"] = text
        else:
            state["description_texts"].append(text)
            _reanalyze(state)
        return state

    if pending == "confirm_submit" and word in YES:
        state["ready"] = True
        return state
    if pending == "confirm_submit" and word in NO:
        state["ready"] = False
        state["pending"] = "description"
        return state

    if source == "voice":
        state["transcripts"].append(text)
    state["description_texts"].append(text)
    _reanalyze(state)
    return state


def handle_photo(state: dict, media_id: int, analysis: dict) -> dict:
    state["photo_media_ids"].append(media_id)
    det = analysis.get("detection", {})
    if det.get("available") and det.get("category"):
        state["photo_category"] = {"category": det["category"], "confidence": det["confidence"]}
    return state


def handle_gps(state: dict, lat: float, lng: float, accuracy: float | None) -> dict:
    state["gps"] = {"lat": lat, "lng": lng, "accuracy": accuracy}
    state["use_gps"] = True
    return state


def build_summary(state: dict, category_info: dict) -> str:
    e = state["entities"]
    cat = state.get("category") or "other"
    info = category_info.get(cat, {"name": cat, "department": "—"})
    loc_parts = []
    if e.get("street"):
        loc_parts.append(e["street"]["text"])
    if e.get("landmark"):
        loc_parts.append(f"near {e['landmark']['text']}")
    if e.get("locality"):
        loc_parts.append(e["locality"]["text"])
    if state.get("manual_location"):
        loc_parts.append(state["manual_location"])
    if state.get("gps") and state.get("use_gps", True):
        loc_parts.append(f"GPS ({state['gps']['lat']:.5f}, {state['gps']['lng']:.5f})")
    lines = [
        f"• Problem: {info['name']}",
        f"• Department: {info['department']}",
        f"• Location: {', '.join(dict.fromkeys(loc_parts)) or 'not given'}",
    ]
    if e.get("duration"):
        lines.append(f"• Duration: {e['duration']['text']}")
    prio = (state.get("analysis") or {}).get("priority")
    if prio:
        lines.append(f"• Suggested priority: {prio['priority']}")
    if state["photo_media_ids"]:
        lines.append(f"• Photos attached: {len(state['photo_media_ids'])}")
    return "\n".join(lines)


def next_turn(state: dict, category_info: dict) -> tuple[dict, str, list[str]]:
    """Decide what to ask next. Returns (state, assistant_message, quick_replies)."""
    names = {c: v["name"] for c, v in category_info.items()}

    has_desc = bool(state["description_texts"]) or bool(state.get("photo_category"))
    if not has_desc:
        state["pending"] = "description"
        return state, _say("description", state), []

    if state.get("category") is None and state.get("photo_category"):
        state["category"] = state["photo_category"]["category"]
        state["category_confidence"] = state["photo_category"]["confidence"]

    if not state["category_confirmed"] and (
        state.get("category") in (None, "other") or state["category_confidence"] < CATEGORY_CONFIDENCE_OK
    ):
        opts = [c for c in (state.get("category_options") or []) if c in names and c != "other"][:3] or \
               [c for c in names if c != "other"][:4]
        state["pending"] = "category_confirm"
        option_text = " / ".join(names[c] for c in opts)
        return state, _say("category_confirm", state, options=option_text), [names[c] for c in opts] + [names.get("other", "Other")]

    pc = state.get("photo_category")
    if (pc and pc["category"] != state["category"] and pc["confidence"] >= 0.5
            and not state["category_confirmed"] and "category" not in state["resolved_conflicts"]):
        state["pending"] = "conflict_category"
        return state, _say("conflict_category", state, photo_cat=names.get(pc["category"], pc["category"]),
                           text_cat=names.get(state["category"], state["category"])), \
            [names.get(pc["category"], pc["category"]), names.get(state["category"], state["category"])]

    if not has_location(state):
        lm = state["entities"].get("landmark")
        if lm and lm.get("generic"):
            state["pending"] = "location_specific"
            return state, _say("location_specific", state, landmark=lm["text"]), ["Share GPS location"]
        state["pending"] = "location"
        return state, _say("location", state), ["Share GPS location"]

    loc = state["entities"].get("locality")
    gps = state.get("gps")
    if gps and loc and loc.get("lat") is not None and "location" not in state["resolved_conflicts"]:
        d = haversine_m(gps["lat"], gps["lng"], loc["lat"], loc["lng"])
        if d > LOCATION_CONFLICT_M:
            state["pending"] = "conflict_location"
            return state, _say("conflict_location", state, km=round(d / 1000, 1), locality=loc["text"]), \
                ["Use my GPS location", "Use the location I typed"]

    state["pending"] = "confirm_submit"
    return state, _say("confirm_submit", state, summary=build_summary(state, category_info)), ["Yes, submit", "No, edit"]

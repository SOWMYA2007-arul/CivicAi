"""Unit tests for the NLP components (run: pytest -q)."""
from app.ai import clarification
from app.ai.language import detect_language
from app.ai.ner import extract_entities
from app.ai.normalizer import normalize
from app.ai.priority import assess_priority

SAME = [
    "எங்கள் தெருவில் இரண்டு நாட்களாக குப்பை எடுக்கவில்லை.",
    "Garbage has not been collected in our street for two days.",
    "Enga street la rendu naala garbage edukala.",
]


def test_language_detection():
    assert [detect_language(t)["language"] for t in SAME] == ["ta", "en", "tanglish"]


def test_three_languages_normalize_to_same_concepts():
    for t in SAME:
        n = normalize(t).text
        assert "garbage" in n and "two" in n and "days" in n, n
        assert "not collected" in n or "not been collected" in n, n


def test_tanglish_spelling_variants():
    assert "water" in normalize("tanni pipe odinju").text
    assert "broken" in normalize("tanni pipe odinju").text


def test_ner_location_and_duration():
    t = "street light work aagala, Gandhi street, Saravana Stores kitta oru vaarama"
    e = extract_entities(t, normalize(t).text)
    assert e["street"]["text"].lower() == "gandhi street"
    assert e["landmark"]["text"] == "Saravana Stores"
    assert e["duration"]["days"] == 7


def test_no_location_invented():
    t = "The streetlight is not working."
    e = extract_entities(t, normalize(t).text)
    assert e["street"] is None and e["landmark"] is None and e["locality"] is None


def test_emergency_rule_across_languages():
    for t in ["The electric pole has fallen and wires are exposed", "current kambam saanjirukku kambi veliya theriyuthu",
              "மின்கம்பம் சாய்ந்து கம்பிகள் வெளியே தெரிகின்றன"]:
        p = assess_priority(t, normalize(t).text, "streetlight", None, use_ml=False)
        assert p["priority"] == "emergency" and p["needs_human_review"], (t, p)


def test_clarification_asks_only_missing_location():
    cats = {"streetlight": {"name": "Streetlight", "department": "Electrical Department"},
            "other": {"name": "Other", "department": "Works"}}
    s = clarification.new_state()
    s = clarification.handle_text(s, "The streetlight is not working.", list(cats))
    s, msg, _ = clarification.next_turn(s, cats)
    assert s["pending"] == "location" and "street name or a nearby landmark" in msg
    s = clarification.handle_text(s, "Near Murugan Temple, Anna Nagar", list(cats))
    s, msg, _ = clarification.next_turn(s, cats)
    assert s["pending"] == "confirm_submit", msg


def test_clarification_does_not_reask_given_location():
    cats = {"streetlight": {"name": "Streetlight", "department": "Electrical Department"},
            "other": {"name": "Other", "department": "Works"}}
    s = clarification.new_state()
    s = clarification.handle_text(s, "Streetlight not working on Gandhi Street near Saravana Stores", list(cats))
    s, _, _ = clarification.next_turn(s, cats)
    assert s["pending"] == "confirm_submit"

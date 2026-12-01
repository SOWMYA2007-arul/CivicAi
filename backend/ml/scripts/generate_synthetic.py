"""Generate a SYNTHETIC multilingual civic complaint dataset for initial development.

Usage (VS Code terminal, inside backend/ with the venv active):
    python -m ml.scripts.generate_synthetic --n 4000

Outputs
  ml/data/synthetic_complaints.csv  - classification/priority dataset
  ml/data/synthetic_ner.jsonl       - token-level BIO labels for NER

IMPORTANT (state this in your report): every row has source="synthetic".
Synthetic data is produced from hand-written templates, so models trained on
it will score optimistically. Each row stores its template_id so evaluation
can hold out whole templates (see evaluate.py), and real citizen complaints
must be collected and evaluated separately (docs/DATASET.md).
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
from pathlib import Path

from app.ai.ner import tokenize_with_offsets
from app.ai.normalizer import normalize
from app.config import load_json_config

OUT_DIR = Path(__file__).resolve().parents[1] / "data"

STREETS_EN = ["Gandhi Street", "Nehru Road", "2nd Cross Street", "Kamarajar Salai", "Bharathi Street", "Church Street",
              "Market Road", "Temple Street", "Periyar Road", "Lake View Road", "Station Road", "4th Main Road",
              "Thiruvalluvar Street", "Mettu Street", "Pillaiyar Koil Street"]
STREETS_TA = ["காந்தி தெரு", "நேரு சாலை", "பாரதி தெரு", "காமராஜர் சாலை", "கோயில் தெரு", "மார்க்கெட் சாலை", "பெரியார் தெரு"]
LANDMARKS_EN = ["Saravana Stores", "Murugan Temple", "Government School", "Apollo Pharmacy", "the bus stand", "SBI Bank",
                "Ration Shop", "Annai Hospital", "St. Mary's Church", "Indian Oil Bunk", "Railway Station",
                "Post Office", "Big Bazaar", "Ganesh Theatre"]
LANDMARKS_TA = ["பேருந்து நிலையம்", "முருகன் கோயில்", "அரசு பள்ளி", "ரேஷன் கடை", "தபால் நிலையம்", "ரயில் நிலையம்"]

DUR = {
    "en": [("for two days", 2), ("for 3 days", 3), ("for a week", 7), ("since yesterday", 1), ("for two weeks", 14),
           ("for a month", 30), ("for 10 days", 10), ("for four days", 4), ("", None), ("", None)],
    "tanglish": [("rendu naala", 2), ("3 naala", 3), ("oru vaarama", 7), ("nethu la irundhu", 1), ("rendu vaarama", 14),
                 ("oru maasama", 30), ("10 naala", 10), ("naalu naala", 4), ("", None), ("", None)],
    "ta": [("இரண்டு நாட்களாக", 2), ("மூன்று நாட்களாக", 3), ("ஒரு வாரமாக", 7), ("நேற்று முதல்", 1), ("ஒரு மாதமாக", 30),
           ("பத்து நாட்களாக", 10), ("", None), ("", None)],
}
DUR["mixed"] = DUR["ta"]

LOC_FORMS = {
    "en": ["on {street}", "near {landmark}", "in {locality}", "on {street} near {landmark}", "near {landmark} in {locality}",
           "on {street}, {locality}", "in our street", ""],
    "tanglish": ["{street} la", "{landmark} kitta", "{landmark} pakkathula", "{locality} la", "{street}, {landmark} kitta",
                 "{locality} {street} la", "enga street la", "enga area la"],
    "ta": ["{street} பகுதியில்", "{landmark} அருகில்", "{locality} பகுதியில்", "{locality} {street} பகுதியில்",
           "{landmark} பக்கத்தில்", "எங்கள் தெருவில்", "எங்கள் பகுதியில்"],
}
LOC_FORMS["mixed"] = LOC_FORMS["ta"]

T = {
    "en": {
        "garbage": ["Garbage has not been collected {loc} {dur}.", "Garbage is piling up {loc} {dur}, nobody came to clear it.",
                    "The garbage truck has not come {loc} {dur}.", "Overflowing dustbin {loc}, waste everywhere {dur}.",
                    "Trash dumped on the roadside {loc} {dur}. Please clear it."],
        "road_damage": ["There is a big pothole {loc} {dur}.", "The road is badly damaged {loc} {dur}.",
                        "Potholes all over the road {loc}, very hard to drive {dur}.", "Road surface broken {loc} {dur}.",
                        "Deep pothole on the road {loc}, vehicles are struggling {dur}."],
        "streetlight": ["The streetlight is not working {loc} {dur}.", "Street lights are off {loc} {dur}, it is very dark at night.",
                        "Streetlight not working {loc} {dur}.", "The lamp post light is broken {loc} {dur}.",
                        "No street light {loc} {dur}, unsafe to walk at night."],
        "water_leakage": ["Water is leaking from a pipe {loc} {dur}.", "Drinking water pipeline burst {loc} {dur}, water is wasted.",
                          "Water leakage {loc} {dur}.", "A water pipe is broken {loc} and water is flowing on the road {dur}."],
        "drainage": ["The drainage is blocked {loc} {dur}.", "Sewage is overflowing on the road {loc} {dur}.",
                     "Drain blocked {loc}, dirty water stagnant {dur}.", "Manhole overflowing {loc} {dur}, bad smell."],
        "fallen_tree": ["A tree has fallen on the road {loc} {dur}.", "Big tree branch fell {loc} {dur}, blocking the way.",
                        "Fallen tree {loc} {dur}, not removed yet."],
        "stray_animals": ["Too many stray dogs {loc} {dur}, people are scared.", "Stray cows roaming on the road {loc} {dur}.",
                          "Stray dogs chasing children {loc} {dur}.", "Cattle sitting in the middle of the road {loc} {dur}."],
        "public_infrastructure": ["The bus shelter is damaged {loc} {dur}.", "Park benches are broken {loc} {dur}.",
                                  "Footpath is broken {loc} {dur}, difficult to walk.", "Public toilet is damaged {loc} {dur}."],
        "other": ["Illegal banners have been put up {loc} {dur}.", "Loud music at night {loc} {dur}, cannot sleep.",
                  "An abandoned vehicle is parked {loc} {dur}.", "Shops have encroached the road {loc} {dur}."],
    },
    "tanglish": {
        "garbage": ["{loc} {dur} garbage edukala.", "{loc} kuppai romba kuvinjirukku, {dur} yaarum edukala.",
                    "{loc} kuppai vandi {dur} varala.", "{loc} kuppai thotti niranji irukku {dur}.", "kuppai {loc} {dur} edukkave illa"],
        "road_damage": ["{loc} road la periya pallam irukku {dur}.", "{loc} road full ah damage aagiduchu {dur}.",
                        "{loc} neraya pallam irukku, vandi otta mudiyala {dur}.", "road odanju irukku {loc} {dur}."],
        "streetlight": ["{loc} street light {dur} eriyala.", "{loc} street light work aagala {dur}.",
                        "{loc} light eriyala, night romba dark ah irukku {dur}.", "{dur} {loc} street light work aagala"],
        "water_leakage": ["{loc} {dur} water leak aaguthu.", "{loc} thanni pipe odanju thanni waste aaguthu {dur}.",
                          "{loc} kudineer pipe leak aagudhu {dur}.", "thanni road la odudhu {loc}, pipe leak {dur}"],
        "drainage": ["{loc} drainage block aagi irukku {dur}.", "{loc} sakkadai thanni road la odudhu {dur}.",
                     "{loc} drainage adachirukku, naatham romba {dur}.", "sakkadai adaippu {loc} {dur}"],
        "fallen_tree": ["{loc} maram vizhundhu kedakku {dur}.", "{loc} periya maram road la vizhunthu irukku {dur}.",
                        "maram vizhunduchu {loc}, yaarum edukala {dur}"],
        "stray_animals": ["{loc} naai thollai romba irukku {dur}.", "{loc} maadu road la suthudhu {dur}.",
                          "{loc} theru naai neraya irukku, pasanga bayapadranga {dur}."],
        "public_infrastructure": ["{loc} bus stop shelter damage aagiduchu {dur}.", "{loc} park bench odanju irukku {dur}.",
                                  "{loc} footpath odanju irukku, nadakka mudiyala {dur}."],
        "other": ["{loc} illegal banner vechirukanga {dur}.", "{loc} rathiri loud music romba sathama irukku {dur}.",
                  "{loc} oru pazhaya car {dur} nikkudhu, yaarum edukala."],
    },
    "ta": {
        "garbage": ["{loc} {dur} குப்பை எடுக்கவில்லை.", "{loc} குப்பை குவிந்து கிடக்கிறது {dur}.",
                    "{loc} குப்பை வண்டி {dur} வரவில்லை.", "{loc} குப்பை தொட்டி நிரம்பி வழிகிறது {dur}."],
        "road_damage": ["{loc} சாலையில் பெரிய பள்ளம் உள்ளது {dur}.", "{loc} சாலை மிகவும் சேதமடைந்துள்ளது {dur}.",
                        "{loc} ரோடு முழுவதும் பள்ளங்கள் உள்ளன {dur}."],
        "streetlight": ["{loc} தெரு விளக்கு {dur} எரியவில்லை.", "{loc} விளக்கு வேலை செய்யவில்லை {dur}.",
                        "{loc} தெருவிளக்கு எரியாததால் இரவில் இருட்டாக உள்ளது {dur}."],
        "water_leakage": ["{loc} குடிநீர் குழாய் உடைந்து தண்ணீர் வீணாகிறது {dur}.", "{loc} தண்ணீர் கசிவு உள்ளது {dur}.",
                          "{loc} குழாயில் இருந்து தண்ணீர் கசிகிறது {dur}."],
        "drainage": ["{loc} சாக்கடை அடைப்பு ஏற்பட்டுள்ளது {dur}.", "{loc} கழிவுநீர் சாலையில் ஓடுகிறது {dur}.",
                     "{loc} வடிகால் அடைத்து தண்ணீர் தேங்கி உள்ளது {dur}."],
        "fallen_tree": ["{loc} மரம் சாலையில் விழுந்து கிடக்கிறது {dur}.", "{loc} பெரிய மரம் விழுந்துள்ளது {dur}."],
        "stray_animals": ["{loc} தெருநாய்கள் தொல்லை அதிகமாக உள்ளது {dur}.", "{loc} மாடுகள் சாலையில் சுற்றித் திரிகின்றன {dur}."],
        "public_infrastructure": ["{loc} பேருந்து நிழற்குடை சேதமடைந்துள்ளது {dur}.", "{loc} பூங்காவில் இருக்கைகள் உடைந்துள்ளன {dur}.",
                                  "{loc} நடைபாதை உடைந்துள்ளது {dur}."],
        "other": ["{loc} சட்டவிரோத பேனர்கள் வைக்கப்பட்டுள்ளன {dur}.", "{loc} இரவில் அதிக சத்தமாக இசை ஒலிக்கிறது {dur}."],
    },
    "mixed": {
        "garbage": ["{loc} garbage {dur} எடுக்கவில்லை.", "{loc} garbage truck {dur} வரவில்லை."],
        "road_damage": ["{loc} road-ல பெரிய pothole இருக்கு {dur}.", "{loc} road damage ஆகி இருக்கு {dur}."],
        "streetlight": ["{loc} street light {dur} எரியவில்லை.", "{loc} street light work ஆகல {dur}."],
        "water_leakage": ["{loc} water pipe leak ஆகுது {dur}.", "{loc} pipe உடைந்து water waste ஆகுது {dur}."],
        "drainage": ["{loc} drainage block ஆகி இருக்கு {dur}.", "{loc} sewage road-ல ஓடுகிறது {dur}."],
        "fallen_tree": ["{loc} tree விழுந்து கிடக்கு {dur}."],
        "stray_animals": ["{loc} stray dogs தொல்லை அதிகம் {dur}."],
        "public_infrastructure": ["{loc} bus shelter உடைந்துள்ளது {dur}."],
        "other": ["{loc} illegal banners வைத்திருக்கிறார்கள் {dur}."],
    },
}

EMERGENCY = {
    "streetlight": {"en": ["The electric pole has fallen and wires are exposed.", "A live wire is hanging low, someone may get an electric shock."],
                    "tanglish": ["current kambam saanjirukku, kambi veliya theriyuthu.", "current kambi thonguthu, shock adikkum pola irukku."],
                    "ta": ["மின்கம்பம் சாய்ந்து கம்பிகள் வெளியே தெரிகின்றன."]},
    "drainage": {"en": ["The manhole is open without a lid, very dangerous.", "Sewage is entering houses."],
                 "tanglish": ["manhole moodi illama open ah irukku, romba danger.", "sakkadai thanni veetukulla varudhu."],
                 "ta": ["மேன்ஹோல் மூடி இல்லாமல் திறந்து உள்ளது.", "கழிவுநீர் வீட்டுக்குள் வருகிறது."]},
    "road_damage": {"en": ["Two bikes fell in the pothole yesterday and people got injured."],
                    "tanglish": ["nethu rendu bike pallathula vizhundhutaanga, accident aagiduchu."],
                    "ta": ["பள்ளத்தில் விழுந்து விபத்து ஏற்பட்டது."]},
    "fallen_tree": {"en": ["The tree has fallen on the electric wires and is blocking the road."],
                    "tanglish": ["maram current kambi mela vizhunthu road block aagiduchu."],
                    "ta": ["மரம் மின்சார கம்பி மீது விழுந்து உள்ளது."]},
    "stray_animals": {"en": ["A stray dog bit a child yesterday."], "tanglish": ["naai oru kozhandhaiya kadichiduchu."],
                      "ta": ["தெருநாய் ஒரு குழந்தையை கடித்து விட்டது."]},
    "water_leakage": {"en": ["Water is leaking near the electric transformer, danger of shock."],
                      "tanglish": ["transformer kitta thanni leak aaguthu, shock adikudhu."],
                      "ta": ["மின்மாற்றி அருகில் தண்ணீர் கசிவு, மின்சார shock அபாயம்."]},
}
HIGH = {
    "en": ["This is on the way to a school, children walk here every day.", "It is on the main road with heavy traffic.",
           "Mosquitoes are breeding and people are getting fever.", "Elderly people find it very difficult."],
    "tanglish": ["idhu school pogura vazhi, pasanga daily nadandhu poranga.", "main road la irukku, traffic romba.",
                 "kosu romba aagiduchu, fever varudhu.", "vayasaanavanga nadakka mudiyala."],
    "ta": ["இது பள்ளிக்குச் செல்லும் வழி, குழந்தைகள் தினமும் நடக்கிறார்கள்.", "கொசு அதிகமாகி காய்ச்சல் பரவுகிறது.",
           "முதியவர்கள் மிகவும் சிரமப்படுகிறார்கள்."],
}
HIGH["mixed"] = HIGH["ta"]
MULTI_STREETLIGHT = {"en": "All the streetlights in the whole street are off.", "tanglish": "whole street la ella light um eriyala.",
                     "ta": "தெரு முழுவதும் பல விளக்குகள் எரியவில்லை.", "mixed": "street முழுவதும் பல lights எரியவில்லை."}
TANGLISH_VARIANTS = {"naala": ["nala", "naalaa", "naal"], "edukala": ["edukkala", "edukale", "edukkale"], "romba": ["rombha", "rumba"],
                     "irukku": ["iruku", "irkku"], "thanni": ["tanni", "thani"], "pallam": ["palam"], "aaguthu": ["aagudhu", "agudhu"],
                     "kuppai": ["kupai", "kuppa"], "eriyala": ["eriyale", "eriyalai"], "vizhundhu": ["vilundhu", "vizhunthu"],
                     "odanju": ["odinju", "udanju"], "rendu": ["randu"], "drainage": ["drainge", "dranage"], "garbage": ["garbge", "garbage"]}
DEPT = {c["code"]: c["department"] for c in load_json_config("categories.json")["categories"]}
DUR_HIGH = load_json_config("priority_rules.json")["duration_high_days"]


def noisy(text: str, lang: str, rng: random.Random) -> str:
    if lang == "tanglish":
        words = text.split(" ")
        for i, w in enumerate(words):
            base = w.strip(".,").lower()
            if base in TANGLISH_VARIANTS and rng.random() < 0.35:
                words[i] = w.lower().replace(base, rng.choice(TANGLISH_VARIANTS[base]))
        text = " ".join(words)
        if rng.random() < 0.5:
            text = text.lower()
    elif lang == "en" and rng.random() < 0.15:
        words = text.split(" ")
        i = rng.randrange(len(words))
        if len(words[i]) > 4:
            j = rng.randrange(1, len(words[i]) - 1)
            words[i] = words[i][:j] + words[i][j + 1:]  # drop a character (typo)
        text = " ".join(words)
    if rng.random() < 0.2:
        text = text.rstrip(".")
    return text


def render(parts: list[tuple[str, str | None]]) -> tuple[str, list[dict]]:
    """parts = [(text, label_or_None)] -> (clean text, spans) with whitespace normalised."""
    text, spans = "", []
    for piece, label in parts:
        if not piece:
            continue
        if text and not text.endswith(" ") and not piece.startswith((" ", ",", ".")):
            text += " "
        start = len(text)
        text += piece
        if label:
            spans.append({"label": label, "start": start, "end": len(text)})
    # collapse whitespace while remapping offsets
    out, mapping = [], []
    for i, ch in enumerate(text):
        if ch == " " and (not out or out[-1] == " "):
            mapping.append(len(out))
            continue
        mapping.append(len(out))
        out.append(ch)
    mapping.append(len(out))
    clean = "".join(out).strip()
    lead = len("".join(out)) - len("".join(out).lstrip())
    for sp in spans:
        sp["start"], sp["end"] = mapping[sp["start"]] - lead, mapping[sp["end"]] - lead
        while sp["end"] > sp["start"] and clean[sp["end"] - 1] == " ":
            sp["end"] -= 1
    return clean, spans


def location_parts(lang: str, rng: random.Random, localities: list[dict]) -> tuple[list[tuple[str, str | None]], str]:
    form = rng.choice(LOC_FORMS[lang])
    ta = lang in ("ta", "mixed")
    street = rng.choice(STREETS_TA if ta and rng.random() < 0.7 else STREETS_EN)
    landmark = rng.choice(LANDMARKS_TA if ta and rng.random() < 0.7 else LANDMARKS_EN)
    loc = rng.choice(localities)
    tamil_alias = next((a for a in loc["aliases"] if re.search(r"[\u0B80-\u0BFF]", a)), loc["name"])
    locality = tamil_alias if ta and rng.random() < 0.7 else loc["name"]
    parts: list[tuple[str, str | None]] = []
    values = []
    for tok in re.split(r"(\{street\}|\{landmark\}|\{locality\})", form):
        if tok == "{street}":
            parts.append((street, "STREET")); values.append(street)
        elif tok == "{landmark}":
            parts.append((landmark, "LANDMARK")); values.append(landmark)
        elif tok == "{locality}":
            parts.append((locality, "LOCALITY")); values.append(locality)
        elif tok.strip():
            parts.append((tok.strip(), None))
    return parts, "; ".join(values)


def make_row(idx: int, rng: random.Random, localities: list[dict]) -> tuple[dict, dict]:
    lang = rng.choices(["en", "tanglish", "ta", "mixed"], weights=[30, 35, 25, 10])[0]
    cat = rng.choices(list(T["en"].keys()), weights=[14, 13, 13, 12, 12, 8, 8, 10, 6])[0]
    t_idx = rng.randrange(len(T[lang][cat]))
    template = noisy(T[lang][cat][t_idx], lang, rng)
    dur_text, dur_days = rng.choice(DUR[lang])
    loc_parts, loc_value = location_parts(lang, rng, localities)

    parts: list[tuple[str, str | None]] = []
    for tok in re.split(r"(\{loc\}|\{dur\})", template):
        if tok == "{loc}":
            parts.extend(loc_parts)
        elif tok == "{dur}":
            parts.append((dur_text, "DURATION" if dur_text else None))
        else:
            parts.append((tok.strip(), None))

    priority, indicators = "normal", []
    mod_lang = "ta" if lang == "mixed" else lang
    r = rng.random()
    if cat in EMERGENCY and r < 0.12:
        parts.append((rng.choice(EMERGENCY[cat][mod_lang]), None))
        priority, indicators = "emergency", ["safety_hazard"]
    elif r < 0.30:
        parts.append((rng.choice(HIGH[lang]), None))
        priority, indicators = "high", ["sensitive_location_or_health"]
    elif cat == "streetlight" and r < 0.38:
        parts.append((MULTI_STREETLIGHT[lang], None))
        priority, indicators = "high", ["multiple_assets"]
    if priority == "normal" and dur_days is not None and dur_days >= DUR_HIGH.get(cat, DUR_HIGH["default"]):
        priority, indicators = "high", ["long_duration"]

    text, spans = render(parts)
    norm = normalize(text).text
    row = {
        "complaint_id": f"SYN-{idx:05d}", "complaint_text": text, "language": lang, "normalized_text": norm,
        "complaint_category": cat, "department": DEPT[cat], "location_entity": loc_value, "duration": dur_text,
        "duration_days": dur_days if dur_days is not None else "", "priority": priority,
        "urgency_indicators": "|".join(indicators), "source": "synthetic", "template_id": f"{lang}:{cat}:{t_idx}",
    }
    toks = tokenize_with_offsets(text)
    labels = ["O"] * len(toks)
    # first token inside each span gets B-, the rest I-
    seen_spans = set()
    for i, (tok, s, e) in enumerate(toks):
        for k, sp in enumerate(spans):
            if s >= sp["start"] and e <= sp["end"]:
                labels[i] = ("I-" if k in seen_spans else "B-") + sp["label"]
                seen_spans.add(k)
                break
    ner = {"id": row["complaint_id"], "language": lang, "template_id": row["template_id"], "text": text,
           "tokens": [t[0] for t in toks], "labels": labels}
    return row, ner


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=4000)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    localities = load_json_config("city.json")["localities"]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows, ners, seen = [], [], set()
    i = 0
    while len(rows) < args.n and i < args.n * 5:
        i += 1
        row, ner = make_row(len(rows) + 1, rng, localities)
        if row["complaint_text"] in seen:
            continue
        seen.add(row["complaint_text"])
        rows.append(row)
        ners.append(ner)
    with open(OUT_DIR / "synthetic_complaints.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    with open(OUT_DIR / "synthetic_ner.jsonl", "w", encoding="utf-8") as f:
        for n in ners:
            f.write(json.dumps(n, ensure_ascii=False) + "\n")
    from collections import Counter

    print(f"Wrote {len(rows)} synthetic rows to {OUT_DIR}")
    print("languages:", dict(Counter(r["language"] for r in rows)))
    print("categories:", dict(Counter(r["complaint_category"] for r in rows)))
    print("priority:", dict(Counter(r["priority"] for r in rows)))


if __name__ == "__main__":
    main()

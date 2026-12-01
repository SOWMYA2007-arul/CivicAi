# Defending CivicAI's technical novelty (reviews and interviews)

Use this structure for each contribution: **problem → what we built → why it is not trivial → evidence**.

1. **Multilingual and code-mixed complaint intelligence.** Tanglish has no standard spelling, and Tamil is
   agglutinative. We normalise all three surface forms into one canonical concept space: lexicon, phonetic key,
   fuzzy matching, English concept synonyms and Tamil longest-prefix stems. A 3-view classifier then reads both
   the canonical and the raw form. *Evidence:* the ablation B1 → B2 → proposed in `docs/EVALUATION.md`.
   *Talking point:* "fastText thinks Tanglish is English, so we built an explainable detector and measured it."

2. **Context-aware clarification.** A slot-filling dialogue manager keeps the state of the complaint. It asks
   only for missing essentials, asks a follow-up when a landmark is too generic ("Which street is the school
   in?"), and detects conflicts between modalities (photo vs text category, GPS vs typed area). *Evidence:* the
   tests `test_clarification_*`; measure the average number of questions vs a static form.

3. **Community-level complaint intelligence.** A combined similarity (semantic, geographic and temporal) with
   hard constraints, used online at submission and in batch with DBSCAN on a precomputed distance matrix.
   Complaints are linked, never merged. The group size feeds back into priority. *Evidence:* the end-to-end
   test links a Tanglish report and a Tamil report of the same leak.

4. **Multimodal evidence fusion.** Text, voice transcripts, photo quality and detection, and GPS are fused into
   one record. Each field remembers its source (`coord_source`, `category_method`), and conflicts go back to the
   citizen instead of being silently resolved.

5. **Safety-aware priority.** Configurable safety rules on normalized text work in all languages with one rule
   set. They are OR-combined with an ML model, duration thresholds and community impact. Emergency always
   requires human review. *Evidence:* emergency recall in the evaluation.

6. **AI-assisted resolution verification.** ORB + RANSAC aligns the before and after photos, and SSIM plus the
   changed-area percentage measure the visible change. A same-scene check catches unrelated photos. The output
   is explicitly supporting evidence; the citizen confirms, and disagreement reopens and flags the complaint.

7. **Grounded department communication (RAG).** Answers are composed only from retrieved records and a process
   knowledge base. The optional LLM rewrite is rejected if it introduces any number or date not in the records.
   This is a concrete, testable anti-hallucination mechanism.

8. **Predictive hotspot risk indicators.** Per-category haversine DBSCAN plus recurrence and trend features give
   a ranked list of hotspots that is presented as risk, not prediction.

**Honest-limitations slide (examiners respect this):** synthetic training data, simulated departments, an
untrained detector, a CPU-sized LLM, and gazetteer-level geocoding. Then show the plan to fix each one
(`docs/ROADMAP.md`).

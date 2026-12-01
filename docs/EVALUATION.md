# Evaluation

Run everything with `python -m ml.scripts.train_all`. Reports are written to `backend/ml/reports/*.json`.

## Results of the development run (SYNTHETIC data only)
These numbers came from the author's development run on 4,000 synthetic rows, using the template-held-out split
(the test templates were never seen in training). They show that the pipeline works and how the ablations
compare. **They are not real-world accuracy.** Re-run them on your machine; small differences are normal.

### Complaint classification (macro-F1, template-held-out)
| System | Accuracy | Macro-F1 |
|---|---|---|
| B0 keyword baseline | 0.781 | 0.719 |
| B1 TF-IDF on raw text (no normalization) | 0.622 | 0.571 |
| B2 TF-IDF on normalized text | 0.951 | 0.923 |
| **Proposed: normalized words+chars + raw chars** | **0.996** | **0.997** |

Random split for comparison: 1.000. This is the template-leakage effect. Always report the harder split.
B1 → B2 shows the contribution of **Tanglish/Tamil normalization** (+0.35 macro-F1).

### Priority
| System | Accuracy | Macro-F1 | Emergency recall | Emergency precision |
|---|---|---|---|---|
| Safety rules only | 0.719 | 0.777 | 0.956 | 0.929 |
| ML only | 0.942 | 0.956 | 1.000 | 1.000 |
| **Proposed rules + ML** | 0.897 | 0.913 | **1.000** | 0.932 |

The combination trades some accuracy for safety: the rules deliberately over-escalate. On synthetic labels the
ML-only model looks better because those labels were produced by the same generator. On real data, the rules are
what protect emergency recall. **Emergency recall is the primary metric.**

### NER (entity-level exact match: STREET, LANDMARK, LOCALITY)
| System | Precision | Recall | F1 |
|---|---|---|---|
| Rules + gazetteer | 0.983 | 0.993 | 0.988 |
| CRF | 1.000 | 1.000 | 1.000 |
| Hybrid (deployed) | 0.983 | 0.993 | 0.988 |

The CRF scores perfectly here because the location phrasings are shared across synthetic templates. Expect it to
drop on real text; that is exactly why the rules are kept as the primary extractor.

### Language identification (rules, all 4,000 rows)
Accuracy 0.937, macro-F1 0.897. Most errors come from short Tanglish sentences with few Tamil-specific words.

### Duplicate detection
With the **char n-gram fallback** (no sentence-transformers installed), pair F1 is 0.68 for semantic + geo + time at
threshold 0.55. Install `sentence-transformers` and re-run `python -m ml.scripts.evaluate --task duplicates` to
measure the multilingual embedding model. This is an important comparison for the report.

## Metrics plan for the final report (fill in only after you run the experiments)
| Component | Metric | Baseline | Data |
|---|---|---|---|
| Language ID | accuracy, macro-F1, confusion | fastText lid.176 | real test set |
| Classification | accuracy, macro-F1 per language, confusion matrix | keyword, TF-IDF raw | real test set |
| Transformer | same | proposed TF-IDF model | `train_transformer_colab.py` on Colab |
| NER | entity P/R/F1 | rules only | real annotated set |
| Priority | **emergency recall**, macro-F1 | rules only, ML only | real test set |
| Duplicates | pair precision/recall/F1 | TF-IDF cosine | real grouped complaints |
| ASR | WER per language, category preserved rate | – | your recorded clips |
| Detection | mAP50, mAP50-95 | – | your image test split |
| Formal text | human rating 1–5 (fluency, faithfulness, completeness), % with invented facts | template | 50 complaints × 2 raters |
| Resolution verification | agreement with humans (accuracy, Cohen's κ) | – | before/after pairs |
| Clarification | avg. questions per complaint, % asking for already-given info | naive "ask everything" form | user study |

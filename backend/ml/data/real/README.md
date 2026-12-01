# Real citizen data goes here

Put REAL annotated complaints here as CSV files with the same columns as
`../synthetic_complaints.csv` (complaint_id, complaint_text, language, complaint_category,
department, location_entity, duration, duration_days, priority, urgency_indicators).
The loader marks them `source=real` automatically.

Optional NER data: `*.jsonl` lines like
`{"id": "R-1", "text": "...", "tokens": [...], "labels": ["O", "B-STREET", ...]}`
(tokenize with `app.ai.ner.tokenize_with_offsets` so tokens match the model).

Never commit personal information (names, phone numbers) - anonymise before annotation.
This folder is git-ignored except for this README.

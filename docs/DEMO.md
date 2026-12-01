# Demonstration workflow (about 10 minutes)

Preparation: Docker is up, the backend is running, the frontend is running, `train_all` has been run and
`app.seed --history 400` has been run. Optionally start Ollama. For a live escalation demo, set
`"ack_hours": 0.02` for `normal` in `backend/config/escalation.json` and restart the backend.

| # | Who | Do | Point out |
|---|---|---|---|
| 1 | Citizen | Report a problem → type `The streetlight is not working.` | Assistant asks **only** for street/landmark |
| 2 | Citizen | Reply `near the school` | Generic landmark → asks which street/area |
| 3 | Citizen | Reply `Gandhi Street, Adyar` → Yes, submit | Summary, formal complaint, Electrical Dept, public ID |
| 4 | Citizen | New report in Tanglish: `Enga area la rendu naala water pipe odanju thanni leak aaguthu` + photo | Language = Tanglish, duration 2 days, "what I understood" panel |
| 5 | Citizen | Share GPS or type `Mylapore, Kutchery Road, Saravana Stores kitta` → submit | Street + landmark + area extracted from citizen's words |
| 6 | 2nd citizen (register) | Tamil: `குடிநீர் குழாய் உடைந்து தண்ணீர் வீணாகிறது`, location `Kutchery Road, Mylapore` | Linked to the same community group, own ID kept |
| 7 | Citizen | Tanglish: `current kambam saanjirukku, kambi veliya theriyuthu, Velachery Gandhi street la` | Emergency → human review, no false "emergency services contacted" claim |
| 8 | Water officer | Open complaint → Acknowledge → "Explain a delay": `Pipe replacement will begin after the material arrives.` | AI analysis panel, deadlines, audit log |
| 9 | Citizen | Ask `Why is my complaint delayed?` and `eppo sari pannuvanga?` | Grounded answers + sources; says "not provided yet" instead of inventing a date |
| 10 | Officer | Upload completion photo → Mark resolved | SSIM / changed area / same-scene confidence |
| 11 | Citizen | "No, problem still exists" | Reopened + admin flagged |
| 12 | Admin | Escalations → Run deadline check now; AI review → accept/correct emergency; Community groups; Hotspots | Config-driven escalation, human-in-the-loop, DBSCAN, risk indicators |
| 13 | Admin | System & audit | Honest status of every AI component (active / fallback / simulated) |

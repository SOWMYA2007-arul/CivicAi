# CivicAI web app (React + TypeScript + Tailwind, Vite)

```powershell
npm install
npm run dev        # http://localhost:5173  (proxies /api -> http://localhost:8000)
npm run build      # type-check + production build into dist/
```

| Path | Who | Page |
|---|---|---|
| /login, /register | everyone | authentication |
| /citizen/new | citizen | AI clarification chat: text, voice (MediaRecorder), photo, GPS + live "what I understood" panel |
| /citizen, /citizen/complaints/:id | citizen | tracking, timeline, department updates, RAG assistant, resolution confirmation |
| /officer, /officer/complaints/:id | officer / dept head | queue, AI analysis, acknowledge, updates, completion photo, resolve |
| /admin | admin | overview charts, complaints, AI review, community groups, escalations, hotspot map, departments/officers/categories, system status & audit log |

Notes
- Uploaded media is never public. Images and audio are fetched with the JWT (`AuthedImage` in `src/components/ui.tsx`).
- Map tiles come from OpenStreetMap (free, needs internet).
- Voice recording needs a browser microphone permission and runs on `localhost` or HTTPS.

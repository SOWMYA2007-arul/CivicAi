"""End-to-end API workflow test: citizen -> AI intake -> department -> escalation -> resolution."""
from datetime import timedelta

import cv2
import numpy as np

from tests.conftest import login


def _jpeg(seed: int, shift: int = 0) -> bytes:
    rng = np.random.default_rng(seed)
    img = (rng.random((360, 480, 3)) * 60 + 80).astype(np.uint8)
    cv2.rectangle(img, (60 + shift, 60), (220 + shift, 200), (20, 20, 20), -1)
    cv2.circle(img, (350, 250), 50, (200, 200, 200), -1)
    ok, buf = cv2.imencode(".jpg", img)
    return buf.tobytes()


def test_full_flow(client):
    # register a new citizen
    r = client.post("/api/auth/register", json={"full_name": "Test Citizen", "email": "t1@example.com",
                                                "password": "secret123", "preferred_language": "en"})
    assert r.status_code == 201, r.text
    cit = {"Authorization": f"Bearer {r.json()['access_token']}"}

    # intake: description without location -> assistant asks for location
    sid = client.post("/api/intake/sessions", headers=cit).json()["session_id"]
    r = client.post(f"/api/intake/sessions/{sid}/message", headers=cit, json={"text": "Enga street la rendu naala water leak aaguthu"})
    body = r.json()
    assert body["pending"] == "location", body
    assert body["understanding"]["category"] == "water_leakage"

    # photo + GPS
    r = client.post(f"/api/intake/sessions/{sid}/photo", headers=cit, files={"file": ("a.jpg", _jpeg(1), "image/jpeg")})
    assert r.status_code == 200, r.text
    r = client.post(f"/api/intake/sessions/{sid}/location", headers=cit, json={"lat": 13.0368, "lng": 80.2676, "accuracy": 15})
    assert r.json()["pending"] == "confirm_submit", r.json()

    # submit
    r = client.post(f"/api/intake/sessions/{sid}/submit", headers=cit)
    assert r.status_code == 201, r.text
    cid = r.json()["complaint_id"]
    assert "Water Supply Department" in r.json()["formal_text"]
    assert "two days" in r.json()["formal_text"]

    # a second citizen reports the same leak in Tamil at the same spot -> linked into a group
    r = client.post("/api/auth/register", json={"full_name": "Second Citizen", "email": "t2@example.com", "password": "secret123"})
    cit2 = {"Authorization": f"Bearer {r.json()['access_token']}"}
    sid2 = client.post("/api/intake/sessions", headers=cit2).json()["session_id"]
    client.post(f"/api/intake/sessions/{sid2}/message", headers=cit2, json={"text": "குடிநீர் குழாய் உடைந்து தண்ணீர் வீணாகிறது"})
    client.post(f"/api/intake/sessions/{sid2}/location", headers=cit2, json={"lat": 13.0369, "lng": 80.2677})
    r2 = client.post(f"/api/intake/sessions/{sid2}/submit", headers=cit2)
    assert r2.status_code == 201, r2.text
    assert r2.json()["group_id"] is not None
    assert r2.json()["complaint_id"] != cid  # each citizen keeps their own complaint

    # citizen cannot see the other citizen's complaint
    assert client.get(f"/api/complaints/{cid}", headers=cit2).status_code == 404

    # officer from Water Supply sees and acknowledges it
    off = login(client, "water.officer@civicai.demo", "Officer@123")
    lst = client.get("/api/officer/complaints", headers=off).json()
    assert any(c["id"] == cid for c in lst)
    detail = client.get(f"/api/complaints/{cid}", headers=off).json()
    assert "email" not in detail["citizen"]  # privacy: officers do not see contact details
    assert client.post(f"/api/officer/complaints/{cid}/acknowledge", headers=off).status_code == 200
    r = client.post(f"/api/officer/complaints/{cid}/updates", headers=off,
                    json={"update_type": "delay", "message": "Pipe replacement will begin after the material arrives."})
    assert r.status_code == 200, r.text

    # officer of another department cannot access it
    other = login(client, "road.officer@civicai.demo", "Officer@123")
    assert client.get(f"/api/complaints/{cid}", headers=other).status_code == 404

    # citizen asks the RAG assistant
    a = client.post(f"/api/complaints/{cid}/ask", headers=cit, json={"question": "Why is my complaint delayed?"}).json()
    assert a["intent"] == "delay" and "material arrives" in a["answer"], a
    e = client.post(f"/api/complaints/{cid}/ask", headers=cit, json={"question": "eppo sari pannuvanga?"}).json()
    assert e["intent"] == "eta" and "not provided an expected completion date" in e["answer"], e

    # resolution requires a completion photo, which is compared with the original
    assert client.post(f"/api/officer/complaints/{cid}/resolve", headers=off, data={"message": "Pipe replaced"}).status_code == 400
    r = client.post(f"/api/officer/complaints/{cid}/completion-photo", headers=off, files={"file": ("b.jpg", _jpeg(1, shift=120), "image/jpeg")})
    assert r.status_code == 200 and r.json()["comparison"] is not None, r.text
    assert client.post(f"/api/officer/complaints/{cid}/resolve", headers=off, data={"message": "Pipe replaced"}).status_code == 200

    # citizen disagrees -> reopened and flagged
    r = client.post(f"/api/complaints/{cid}/feedback", headers=cit, json={"is_resolved": False, "comment": "Still leaking"})
    assert r.json()["status"] == "reopened"

    # escalation: pretend deadlines have passed
    from app.database import SessionLocal
    from app.models import Complaint
    from app.services.workflow import now_utc, run_escalation_check

    db = SessionLocal()
    c2 = db.get(Complaint, r2.json()["complaint_id"])
    c2.due_ack_at = now_utc() - timedelta(hours=1)
    c2.due_resolve_at = now_utc() - timedelta(hours=100)
    db.commit()
    actions = run_escalation_check(db)
    db.close()
    assert any(x["level"] >= 1 for x in actions)

    adm = login(client, "admin@civicai.demo", "Admin@123")
    st = client.get("/api/admin/stats", headers=adm).json()
    assert st["total"] >= 2
    assert client.get("/api/admin/groups", headers=adm).json()
    assert client.get("/api/admin/escalations", headers=adm).json()
    assert client.get("/api/admin/stats", headers=cit).status_code == 403
    rc = client.post("/api/admin/groups/recluster", headers=adm).json()
    assert rc["complaints_considered"] >= 2
    status = client.get("/api/system/ai-status").json()
    assert status["departments"]["status"] == "simulated"

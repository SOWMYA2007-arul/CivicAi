"""Test setup: an isolated SQLite database and media folder, no scheduler, no LLM."""
import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="civicai_test_")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["MEDIA_DIR"] = f"{_tmp}/media"
os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["LLM_ENABLED"] = "false"
os.environ["USE_TRANSFORMER_EMBEDDINGS"] = "false"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from app.database import SessionLocal, init_db
    from app.main import app
    from app.seed import seed_users, upsert_reference

    init_db()
    db = SessionLocal()
    upsert_reference(db)
    seed_users(db)
    db.commit()
    db.close()
    with TestClient(app) as c:
        yield c


def login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}

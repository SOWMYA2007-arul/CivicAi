"""Seed the database with configured departments/categories, SIMULATED officers, demo users
and (optionally) SYNTHETIC historical complaints for the analytics/hotspot dashboard.

Usage (inside backend/, venv active):
    python -m app.seed                 # departments, categories, users
    python -m app.seed --history 400   # + 400 synthetic historical complaints (marked is_synthetic)

Demo logins (change in production!):
    admin@civicai.demo      / Admin@123
    citizen@civicai.demo    / Citizen@123
    <dept>.officer@civicai.demo / Officer@123   e.g. road.officer@civicai.demo
    <dept>.head@civicai.demo    / Officer@123
"""
from __future__ import annotations

import argparse
import csv
import math
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import load_json_config
from app.database import SessionLocal, init_db
from app.models import (
    Category,
    Complaint,
    ComplaintLocation,
    ComplaintStatusHistory,
    Department,
    Officer,
    Role,
    Status,
    User,
)
from app.security import hash_password

DATA = Path(__file__).resolve().parents[1] / "ml" / "data" / "synthetic_complaints.csv"


def upsert_reference(db) -> None:
    cfg = load_json_config("categories.json")
    depts = {}
    for d in cfg["departments"]:
        obj = db.query(Department).filter_by(code=d["code"]).first()
        if not obj:
            obj = Department(code=d["code"], name=d["name"], description=d["description"], is_simulated=True)
            db.add(obj)
            db.flush()
        depts[d["code"]] = obj
    for c in cfg["categories"]:
        obj = db.query(Category).filter_by(code=c["code"]).first()
        if not obj:
            db.add(Category(code=c["code"], name=c["name"], department_id=depts[c["department"]].id))
    db.flush()


def ensure_user(db, email: str, name: str, password: str, role: str, phone: str | None = None) -> User:
    u = db.query(User).filter_by(email=email).first()
    if not u:
        u = User(email=email, full_name=name, password_hash=hash_password(password), role=role, phone=phone)
        db.add(u)
        db.flush()
    return u


def seed_users(db) -> None:
    ensure_user(db, "admin@civicai.demo", "City Administrator (Demo)", "Admin@123", Role.ADMIN)
    ensure_user(db, "citizen@civicai.demo", "Demo Citizen", "Citizen@123", Role.CITIZEN, "9000000001")
    for d in db.query(Department).all():
        slug = d.code.lower()
        for level, role, desig, suffix in ((1, Role.OFFICER, "Assistant Engineer", "officer"),
                                           (2, Role.DEPT_HEAD, "Executive Engineer (Head)", "head")):
            u = ensure_user(db, f"{slug}.{suffix}@civicai.demo", f"{d.name.split()[0]} {suffix.title()} (Simulated)",
                            "Officer@123", role)
            if not db.query(Officer).filter_by(user_id=u.id).first():
                db.add(Officer(user_id=u.id, department_id=d.id, designation=desig, level=level))
    db.flush()


def _jitter(lat: float, lng: float, radius_m: float, rng: random.Random) -> tuple[float, float]:
    r = radius_m * math.sqrt(rng.random())
    t = rng.random() * 2 * math.pi
    return lat + (r * math.cos(t)) / 111_320, lng + (r * math.sin(t)) / (111_320 * math.cos(math.radians(lat)))


def seed_history(db, n: int, seed: int = 11) -> int:
    """Synthetic historical complaints with a few recurring hotspots (clearly flagged is_synthetic=True)."""
    if not DATA.exists():
        print("Synthetic dataset not found - run: python -m ml.scripts.generate_synthetic")
        return 0
    rng = random.Random(seed)
    rows = list(csv.DictReader(open(DATA, encoding="utf-8")))
    by_cat: dict[str, list[dict]] = {}
    for r in rows:
        by_cat.setdefault(r["complaint_category"], []).append(r)
    cats = {c.code: c for c in db.query(Category).all()}
    locs = load_json_config("city.json")["localities"]
    citizen = db.query(User).filter_by(email="citizen@civicai.demo").first()
    now = datetime.now(timezone.utc)
    hotspot_defs = [("road_damage", "Velachery"), ("garbage", "T. Nagar"), ("drainage", "Saidapet"),
                    ("streetlight", "Anna Nagar"), ("water_leakage", "Mylapore"), ("garbage", "Perambur")]
    loc_by_name = {l["name"]: l for l in locs}
    hotspot_centres = [(cat, _jitter(loc_by_name[name]["lat"], loc_by_name[name]["lng"], 400, rng), name) for cat, name in hotspot_defs]
    made = 0
    for i in range(n):
        if rng.random() < 0.45:
            cat, (hlat, hlng), lname = rng.choice(hotspot_centres)
            lat, lng = _jitter(hlat, hlng, 120, rng)
        else:
            cat = rng.choice(list(by_cat.keys()))
            loc = rng.choice(locs)
            lname = loc["name"]
            lat, lng = _jitter(loc["lat"], loc["lng"], 1500, rng)
        row = rng.choice(by_cat[cat])
        created = now - timedelta(days=rng.uniform(1, 540))
        closed = rng.random() < 0.9 and created < now - timedelta(days=10)
        c = Complaint(citizen_id=citizen.id, category_id=cats[cat].id, department_id=cats[cat].department_id,
                      original_text=row["complaint_text"], original_language=row["language"],
                      normalized_text=row["normalized_text"], formal_text="(synthetic historical record)",
                      priority=row["priority"], status=Status.CLOSED if closed else Status.ASSIGNED, is_synthetic=True,
                      created_at=created, updated_at=created,
                      resolved_at=created + timedelta(days=rng.uniform(1, 9)) if closed else None,
                      closed_at=created + timedelta(days=rng.uniform(2, 10)) if closed else None, input_modes=["text"])
        db.add(c)
        db.flush()
        c.public_id = f"SYN-{created:%Y}-{c.id:06d}"
        db.add(ComplaintLocation(complaint_id=c.id, latitude=lat, longitude=lng, coord_source="synthetic", locality=lname))
        db.add(ComplaintStatusHistory(complaint_id=c.id, from_status=None, to_status=c.status, note="synthetic seed",
                                      created_at=created))
        made += 1
    return made


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--history", type=int, default=0, help="number of synthetic historical complaints to add")
    args = ap.parse_args()
    init_db()
    db = SessionLocal()
    try:
        upsert_reference(db)
        seed_users(db)
        n = seed_history(db, args.history) if args.history else 0
        db.commit()
        print(f"Seed complete. Departments={db.query(Department).count()} Officers={db.query(Officer).count()} "
              f"Synthetic history added={n}")
        print("Logins: admin@civicai.demo/Admin@123, citizen@civicai.demo/Citizen@123, "
              "road.officer@civicai.demo/Officer@123 (see app/seed.py for all)")
    finally:
        db.close()


if __name__ == "__main__":
    main()

"""Registration, login and profile."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Role, User
from app.schemas import LoginIn, ProfileIn, RegisterIn, TokenOut, UserOut
from app.security import audit, create_access_token, get_current_user, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


def user_out(u: User) -> UserOut:
    o = u.officer_profile
    return UserOut(id=u.id, full_name=u.full_name, email=u.email, phone=u.phone, role=u.role,
                   preferred_language=u.preferred_language,
                   department=o.department.name if o and o.department else None, officer_level=o.level if o else None)


@router.post("/register", response_model=TokenOut, status_code=201)
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == body.email.lower()).first():
        raise HTTPException(409, "An account with this email already exists")
    u = User(full_name=body.full_name.strip(), email=body.email.lower(), phone=body.phone,
             password_hash=hash_password(body.password), role=Role.CITIZEN, preferred_language=body.preferred_language)
    db.add(u)
    db.flush()
    audit(db, u, "register", "user", u.id, request=request)
    db.commit()
    return TokenOut(access_token=create_access_token(u), user=user_out(u))


def _login(email: str, password: str, request: Request, db: Session) -> TokenOut:
    u = db.query(User).filter(User.email == email.lower()).first()
    if not u or not verify_password(password, u.password_hash) or not u.is_active:
        raise HTTPException(401, "Incorrect email or password")
    audit(db, u, "login", "user", u.id, request=request)
    db.commit()
    return TokenOut(access_token=create_access_token(u), user=user_out(u))


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    return _login(body.email, body.password, request, db)


@router.post("/token", response_model=TokenOut, include_in_schema=True)
def token(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """OAuth2 form login used by the Swagger UI 'Authorize' button (username = email)."""
    return _login(form.username, form.password, request, db)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user_out(user)


@router.patch("/me", response_model=UserOut)
def update_me(body: ProfileIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(user, k, v)
    db.commit()
    return user_out(user)

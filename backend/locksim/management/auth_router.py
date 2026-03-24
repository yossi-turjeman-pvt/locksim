"""
Dashboard authentication endpoints.
"""
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from locksim.core.session_auth import (
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_SECONDS,
    create_dashboard_session_token,
    get_dashboard_user,
    hash_password,
    verify_password,
)
from locksim.database import get_db
from locksim.models import Account, Company, User

router = APIRouter(prefix="/mgmt/auth")


class RegisterBody(BaseModel):
    company_name: str
    email: str
    password: str


class LoginBody(BaseModel):
    email: str
    password: str


@router.post("/register", status_code=201)
def register(body: RegisterBody, response: Response, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == body.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    if db.query(Company).filter(Company.name == body.company_name).first():
        raise HTTPException(status_code=400, detail="Company name already registered")

    company = Company(name=body.company_name)
    user = User(company=company, email=body.email, password_hash=hash_password(body.password), role="owner")
    db.add_all([company, user])
    db.flush()

    # If this is the first dashboard user, adopt any legacy demo data into the new company.
    if db.query(User).count() == 1:
        db.query(Account).filter(Account.company_id.is_(None)).update({"company_id": company.id})

    db.commit()
    db.refresh(user)

    token = create_dashboard_session_token(user_id=user.id, company_id=user.company_id)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=False,
        max_age=SESSION_MAX_AGE_SECONDS,
        path="/",
    )

    return {
        "user": {
            "id": user.id,
            "email": user.email,
            "role": user.role,
            "company_id": user.company_id,
            "company_name": company.name,
        }
    }


@router.post("/login")
def login(body: LoginBody, response: Response, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    token = create_dashboard_session_token(user_id=user.id, company_id=user.company_id)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=False,
        max_age=SESSION_MAX_AGE_SECONDS,
        path="/",
    )
    return {
        "user": {
            "id": user.id,
            "email": user.email,
            "role": user.role,
            "company_id": user.company_id,
            "company_name": user.company.name,
        }
    }


@router.post("/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


@router.get("/me")
def me(user: User = Depends(get_dashboard_user)):
    return {
        "user": {
            "id": user.id,
            "email": user.email,
            "role": user.role,
            "company_id": user.company_id,
            "company_name": user.company.name,
        }
    }

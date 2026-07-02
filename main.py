"""
Haushalts-Backend – FastAPI + SQLite + JWT
Render.com: set SECRET_KEY (generate) + ALLOWED_ORIGINS env vars
"""

import os
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel, field_validator
from sqlalchemy import (
    create_engine, Column, Integer, String, Float,
    DateTime, ForeignKey, Enum, Text
)
from sqlalchemy.orm import declarative_base, sessionmaker, Session, relationship
import enum

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-in-production")
ALGORITHM  = "HS256"
TOKEN_TTL  = 60 * 24 * 7   # 7 days in minutes

raw_origins = os.environ.get("ALLOWED_ORIGINS", "*")
ALLOWED_ORIGINS = [o.strip() for o in raw_origins.split(",") if o.strip()] or ["*"]

# SQLite – use /data if writable (Render disk), else local
DB_PATH = "haushalts.db"
if os.path.isdir("/data") and os.access("/data", os.W_OK):
    DB_PATH = "/data/haushalts.db"

engine = create_engine(
    f"sqlite:///{DB_PATH}",
    connect_args={"check_same_thread": False}
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

pwd_ctx = CryptContext(schemes=["bcrypt"], deprecated="auto", bcrypt__rounds=12)
oauth2  = OAuth2PasswordBearer(tokenUrl="/auth/token")

# ---------------------------------------------------------------------------
# Database models
# ---------------------------------------------------------------------------
class TransactionType(str, enum.Enum):
    income  = "income"
    expense = "expense"

class User(Base):
    __tablename__ = "users"
    id         = Column(Integer, primary_key=True)
    username   = Column(String(50), unique=True, nullable=False)
    email      = Column(String(120), unique=True, nullable=False)
    hashed_pw  = Column(String, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    transactions = relationship("Transaction", back_populates="user", cascade="all, delete")
    categories   = relationship("Category",    back_populates="user", cascade="all, delete")

class Category(Base):
    __tablename__ = "categories"
    id      = Column(Integer, primary_key=True)
    name    = Column(String(60), nullable=False)
    icon    = Column(String(10), default="📂")
    type    = Column(Enum(TransactionType), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    user    = relationship("User", back_populates="categories")
    transactions = relationship("Transaction", back_populates="category")

class Transaction(Base):
    __tablename__ = "transactions"
    id          = Column(Integer, primary_key=True)
    amount      = Column(Float, nullable=False)
    type        = Column(Enum(TransactionType), nullable=False)
    description = Column(String(200), default="")
    note        = Column(Text, default="")
    date        = Column(String(10), nullable=False)   # ISO YYYY-MM-DD
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=True)
    user_id     = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at  = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    user        = relationship("User",     back_populates="transactions")
    category    = relationship("Category", back_populates="transactions")

Base.metadata.create_all(bind=engine)

# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------
class UserRegister(BaseModel):
    username: str
    email:    str
    password: str

    @field_validator("username")
    @classmethod
    def username_valid(cls, v):
        if not re.match(r"^[a-zA-Z0-9_]{3,50}$", v):
            raise ValueError("Benutzername: 3–50 Zeichen, nur Buchstaben/Zahlen/_")
        return v

    @field_validator("password")
    @classmethod
    def password_length(cls, v):
        if len(v) < 6:
            raise ValueError("Passwort muss mindestens 6 Zeichen lang sein")
        return v

class Token(BaseModel):
    access_token: str
    token_type:   str

class CategoryCreate(BaseModel):
    name: str
    icon: str = "📂"
    type: TransactionType

class CategoryOut(BaseModel):
    id:   int
    name: str
    icon: str
    type: TransactionType

    class Config:
        from_attributes = True

class TransactionCreate(BaseModel):
    amount:      float
    type:        TransactionType
    description: str = ""
    note:        str = ""
    date:        str         # YYYY-MM-DD
    category_id: Optional[int] = None

    @field_validator("amount")
    @classmethod
    def positive_amount(cls, v):
        if v <= 0:
            raise ValueError("Betrag muss positiv sein")
        return round(v, 2)

class TransactionOut(BaseModel):
    id:          int
    amount:      float
    type:        TransactionType
    description: str
    note:        str
    date:        str
    category_id: Optional[int]
    category:    Optional[CategoryOut]
    created_at:  datetime

    class Config:
        from_attributes = True

class MonthlySummary(BaseModel):
    month:        str   # YYYY-MM
    total_income: float
    total_expense: float
    balance:      float
    count:        int

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def verify_password(plain: str, hashed: str) -> bool:
    return pwd_ctx.verify(plain, hashed)

def hash_password(pw: str) -> str:
    return pwd_ctx.hash(pw)

def create_token(data: dict, expires_minutes: int = TOKEN_TTL) -> str:
    payload = data.copy()
    payload["exp"] = datetime.now(timezone.utc) + timedelta(minutes=expires_minutes)
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

def get_current_user(token: str = Depends(oauth2), db: Session = Depends(get_db)) -> User:
    cred_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Ungültiges Token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if not username:
            raise cred_exc
    except JWTError:
        raise cred_exc
    user = db.query(User).filter(User.username == username).first()
    if not user:
        raise cred_exc
    return user

DEFAULT_CATEGORIES = [
    ("Gehalt",        "💼", TransactionType.income),
    ("Nebeneinkommen","💰", TransactionType.income),
    ("Sonstiges",     "➕", TransactionType.income),
    ("Miete",         "🏠", TransactionType.expense),
    ("Lebensmittel",  "🛒", TransactionType.expense),
    ("Transport",     "🚗", TransactionType.expense),
    ("Gesundheit",    "💊", TransactionType.expense),
    ("Freizeit",      "🎮", TransactionType.expense),
    ("Kleidung",      "👗", TransactionType.expense),
    ("Versicherung",  "🛡", TransactionType.expense),
    ("Strom/Gas",     "⚡", TransactionType.expense),
    ("Telefon/Internet","📱",TransactionType.expense),
    ("Sonstiges",     "📦", TransactionType.expense),
]

def seed_default_categories(user: User, db: Session):
    for name, icon, t in DEFAULT_CATEGORIES:
        db.add(Category(name=name, icon=icon, type=t, user_id=user.id))
    db.commit()

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
app = FastAPI(title="Haushalts-Backend", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Auth ---
@app.post("/auth/register", status_code=201)
def register(data: UserRegister, db: Session = Depends(get_db)):
    if db.query(User).filter(User.username == data.username).first():
        raise HTTPException(400, "Benutzername bereits vergeben")
    if db.query(User).filter(User.email == data.email).first():
        raise HTTPException(400, "E-Mail bereits registriert")
    user = User(username=data.username, email=data.email, hashed_pw=hash_password(data.password))
    db.add(user); db.commit(); db.refresh(user)
    seed_default_categories(user, db)
    token = create_token({"sub": user.username})
    return {"access_token": token, "token_type": "bearer", "username": user.username}

@app.post("/auth/token", response_model=Token)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == form.username).first()
    if not user or not verify_password(form.password, user.hashed_pw):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Falsche Zugangsdaten")
    token = create_token({"sub": user.username})
    return {"access_token": token, "token_type": "bearer"}

@app.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return {"username": user.username, "email": user.email}

# --- Categories ---
@app.get("/categories", response_model=list[CategoryOut])
def list_categories(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Category).filter(Category.user_id == user.id).all()

@app.post("/categories", response_model=CategoryOut, status_code=201)
def create_category(data: CategoryCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cat = Category(**data.model_dump(), user_id=user.id)
    db.add(cat); db.commit(); db.refresh(cat)
    return cat

@app.delete("/categories/{cat_id}", status_code=204)
def delete_category(cat_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cat = db.query(Category).filter(Category.id == cat_id, Category.user_id == user.id).first()
    if not cat:
        raise HTTPException(404, "Kategorie nicht gefunden")
    db.delete(cat); db.commit()

# --- Transactions ---
@app.get("/transactions", response_model=list[TransactionOut])
def list_transactions(
    month: Optional[str] = None,
    type:  Optional[str] = None,
    user:  User    = Depends(get_current_user),
    db:    Session = Depends(get_db),
):
    q = db.query(Transaction).filter(Transaction.user_id == user.id)
    if month:
        q = q.filter(Transaction.date.startswith(month))
    if type and type in ("income", "expense"):
        q = q.filter(Transaction.type == type)
    return q.order_by(Transaction.date.desc(), Transaction.created_at.desc()).all()

@app.post("/transactions", response_model=TransactionOut, status_code=201)
def create_transaction(data: TransactionCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if data.category_id:
        cat = db.query(Category).filter(Category.id == data.category_id, Category.user_id == user.id).first()
        if not cat:
            raise HTTPException(400, "Kategorie nicht gefunden")
    tx = Transaction(**data.model_dump(), user_id=user.id)
    db.add(tx); db.commit(); db.refresh(tx)
    return tx

@app.put("/transactions/{tx_id}", response_model=TransactionOut)
def update_transaction(tx_id: int, data: TransactionCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tx = db.query(Transaction).filter(Transaction.id == tx_id, Transaction.user_id == user.id).first()
    if not tx:
        raise HTTPException(404, "Transaktion nicht gefunden")
    for k, v in data.model_dump().items():
        setattr(tx, k, v)
    db.commit(); db.refresh(tx)
    return tx

@app.delete("/transactions/{tx_id}", status_code=204)
def delete_transaction(tx_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tx = db.query(Transaction).filter(Transaction.id == tx_id, Transaction.user_id == user.id).first()
    if not tx:
        raise HTTPException(404, "Transaktion nicht gefunden")
    db.delete(tx); db.commit()

# --- Summary ---
@app.get("/summary")
def monthly_summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    txs = db.query(Transaction).filter(Transaction.user_id == user.id).all()
    months: dict[str, dict] = {}
    for tx in txs:
        m = tx.date[:7]
        if m not in months:
            months[m] = {"income": 0.0, "expense": 0.0, "count": 0}
        months[m][tx.type.value] += tx.amount
        months[m]["count"] += 1
    result = []
    for month, d in sorted(months.items(), reverse=True):
        result.append({
            "month":         month,
            "total_income":  round(d["income"],  2),
            "total_expense": round(d["expense"], 2),
            "balance":       round(d["income"] - d["expense"], 2),
            "count":         d["count"],
        })
    return result

@app.get("/")
def root():
    return {"service": "Haushalts-Backend", "status": "ok", "version": "1.0.0"}

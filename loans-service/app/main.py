"""
loans-service : microservice de gestion des emprunts.
Version 2 : PostgreSQL via SQLAlchemy.
"""
from fastapi import FastAPI, HTTPException, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, Column, String, DateTime
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from datetime import datetime, timedelta
from typing import Optional
import os
import uuid
import httpx

# ---------- Config DB ----------
DB_USER = os.getenv("POSTGRES_USER", "loansuser")
DB_PASSWORD = os.getenv("POSTGRES_PASSWORD", "loansPass2026")
DB_NAME = os.getenv("POSTGRES_DB", "loansdb")
DB_HOST = os.getenv("DB_HOST", "postgres-loans")
DB_PORT = os.getenv("DB_PORT", "5432")

DATABASE_URL = f"postgresql+psycopg://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

engine = create_engine(DATABASE_URL, pool_pre_ping=True, pool_size=5, max_overflow=10)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

BOOKS_SERVICE_URL = os.getenv("BOOKS_SERVICE_URL", "http://books-service")
HTTP_TIMEOUT = 5.0


class Base(DeclarativeBase):
    pass


# ---------- Modèle SQLAlchemy ----------
class LoanDB(Base):
    __tablename__ = "loans"
    id = Column(String, primary_key=True)
    book_id = Column(String, nullable=False, index=True)
    book_title = Column(String(200), nullable=False)
    borrower_name = Column(String(100), nullable=False)
    borrowed_at = Column(DateTime, nullable=False)
    due_at = Column(DateTime, nullable=False)
    returned_at = Column(DateTime, nullable=True)


# ---------- Modèles Pydantic ----------
class LoanCreate(BaseModel):
    book_id: str = Field(..., min_length=1)
    borrower_name: str = Field(..., min_length=1, max_length=100)
    days: int = Field(default=14, ge=1, le=90)


class Loan(BaseModel):
    id: str
    book_id: str
    book_title: str
    borrower_name: str
    borrowed_at: datetime
    due_at: datetime
    returned_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ---------- App ----------
app = FastAPI(title="Loans Service", version="2.0.0")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)


# ---------- Client HTTP vers books-service ----------
async def fetch_book(book_id: str) -> dict:
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
        response = await client.get(f"{BOOKS_SERVICE_URL}/books/{book_id}")
        if response.status_code == 404:
            raise HTTPException(status_code=404, detail=f"Book {book_id} not found in catalog")
        response.raise_for_status()
        return response.json()


async def update_book_availability(book_id: str, available: bool) -> None:
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
        response = await client.patch(
            f"{BOOKS_SERVICE_URL}/books/{book_id}/availability",
            params={"available": available},
        )
        response.raise_for_status()


# ---------- Endpoints ----------

@app.get("/health")
def health():
    return {"status": "healthy", "service": "loans-service"}


@app.get("/loans", response_model=list[Loan])
def list_loans(db: Session = Depends(get_db)):
    return db.query(LoanDB).all()


@app.get("/loans/{loan_id}", response_model=Loan)
def get_loan(loan_id: str, db: Session = Depends(get_db)):
    loan = db.query(LoanDB).filter(LoanDB.id == loan_id).first()
    if loan is None:
        raise HTTPException(status_code=404, detail="Loan not found")
    return loan


@app.post("/loans", response_model=Loan, status_code=status.HTTP_201_CREATED)
async def create_loan(payload: LoanCreate, db: Session = Depends(get_db)):
    # 1. Valider via books-service
    try:
        book = await fetch_book(payload.book_id)
    except httpx.RequestError as e:
        raise HTTPException(status_code=503, detail=f"books-service unavailable: {e}")

    if not book.get("available"):
        raise HTTPException(status_code=409, detail="Book is not available for loan")

    # 2. Marquer indisponible
    try:
        await update_book_availability(payload.book_id, available=False)
    except httpx.RequestError as e:
        raise HTTPException(status_code=503, detail=f"books-service unavailable: {e}")

    # 3. Persister l'emprunt
    now = datetime.utcnow()
    loan = LoanDB(
        id=str(uuid.uuid4()),
        book_id=payload.book_id,
        book_title=book["title"],
        borrower_name=payload.borrower_name,
        borrowed_at=now,
        due_at=now + timedelta(days=payload.days),
    )
    db.add(loan)
    db.commit()
    db.refresh(loan)
    return loan


@app.post("/loans/{loan_id}/return", response_model=Loan)
async def return_loan(loan_id: str, db: Session = Depends(get_db)):
    loan = db.query(LoanDB).filter(LoanDB.id == loan_id).first()
    if loan is None:
        raise HTTPException(status_code=404, detail="Loan not found")
    if loan.returned_at is not None:
        raise HTTPException(status_code=409, detail="Loan already returned")

    try:
        await update_book_availability(loan.book_id, available=True)
    except httpx.RequestError as e:
        raise HTTPException(status_code=503, detail=f"books-service unavailable: {e}")

    loan.returned_at = datetime.utcnow()
    db.commit()
    db.refresh(loan)
    return loan
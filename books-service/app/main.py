"""
books-service : microservice de gestion du catalogue de livres.
Version 2 : PostgreSQL via SQLAlchemy.
"""
from fastapi import FastAPI, HTTPException, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, Column, String, Boolean
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from typing import Optional
import os
import uuid

# ---------- Configuration DB ----------
# Lu depuis variables d'environnement injectées par k8s depuis le Secret
DB_USER = os.getenv("POSTGRES_USER", "booksuser")
DB_PASSWORD = os.getenv("POSTGRES_PASSWORD", "booksPass2026")
DB_NAME = os.getenv("POSTGRES_DB", "booksdb")
DB_HOST = os.getenv("DB_HOST", "postgres-books")
DB_PORT = os.getenv("DB_PORT", "5432")

DATABASE_URL = f"postgresql+psycopg://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

# pool_pre_ping : teste la connexion avant chaque requête (évite erreurs sur connexions coupées)
engine = create_engine(DATABASE_URL, pool_pre_ping=True, pool_size=5, max_overflow=10)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


# ---------- Modèle SQLAlchemy (table en DB) ----------
class BookDB(Base):
    __tablename__ = "books"
    id = Column(String, primary_key=True)
    title = Column(String(200), nullable=False)
    author = Column(String(100), nullable=False)
    isbn = Column(String(20), nullable=True)
    available = Column(Boolean, default=True, nullable=False)


# ---------- Modèles Pydantic (API) ----------
class BookCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    author: str = Field(..., min_length=1, max_length=100)
    isbn: Optional[str] = Field(None, max_length=20)
    available: bool = True


class Book(BookCreate):
    id: str

    class Config:
        from_attributes = True  # pour convertir depuis BookDB


# ---------- App ----------
app = FastAPI(title="Books Service", version="2.0.0")


def get_db():
    """Dependency injection : ouvre une session DB par requête, la ferme à la fin."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.on_event("startup")
def startup():
    """Au démarrage : crée les tables si elles n'existent pas + seed."""
    Base.metadata.create_all(bind=engine)
    # Seed : ajouter des livres de démo si la table est vide
    db = SessionLocal()
    try:
        if db.query(BookDB).count() == 0:
            seed = [
                {"title": "Clean Code", "author": "Robert C. Martin", "isbn": "9780132350884"},
                {"title": "The Pragmatic Programmer", "author": "David Thomas", "isbn": "9780135957059"},
                {"title": "Designing Data-Intensive Applications", "author": "Martin Kleppmann", "isbn": "9781449373320"},
            ]
            for b in seed:
                db.add(BookDB(id=str(uuid.uuid4()), available=True, **b))
            db.commit()
    finally:
        db.close()


# ---------- Endpoints ----------

@app.get("/health")
def health():
    return {"status": "healthy", "service": "books-service"}


@app.get("/books", response_model=list[Book])
def list_books(db: Session = Depends(get_db)):
    return db.query(BookDB).all()


@app.get("/books/{book_id}", response_model=Book)
def get_book(book_id: str, db: Session = Depends(get_db)):
    book = db.query(BookDB).filter(BookDB.id == book_id).first()
    if book is None:
        raise HTTPException(status_code=404, detail="Book not found")
    return book


@app.post("/books", response_model=Book, status_code=status.HTTP_201_CREATED)
def create_book(payload: BookCreate, db: Session = Depends(get_db)):
    book = BookDB(id=str(uuid.uuid4()), **payload.model_dump())
    db.add(book)
    db.commit()
    db.refresh(book)
    return book


@app.delete("/books/{book_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_book(book_id: str, db: Session = Depends(get_db)):
    book = db.query(BookDB).filter(BookDB.id == book_id).first()
    if book is None:
        raise HTTPException(status_code=404, detail="Book not found")
    db.delete(book)
    db.commit()


@app.patch("/books/{book_id}/availability", response_model=Book)
def set_availability(book_id: str, available: bool, db: Session = Depends(get_db)):
    book = db.query(BookDB).filter(BookDB.id == book_id).first()
    if book is None:
        raise HTTPException(status_code=404, detail="Book not found")
    book.available = available
    db.commit()
    db.refresh(book)
    return book



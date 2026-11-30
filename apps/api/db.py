"""One aggregate row per fictional care session; transitions lock it atomically."""
import os
from sqlalchemy import create_engine, String, JSON, ForeignKey, Integer
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

url = os.getenv('DATABASE_URL', 'sqlite:///./saath.db')
if url.startswith('postgres://'):
    url = url.replace('postgres://', 'postgresql+psycopg://', 1)
elif url.startswith('postgresql://'):
    url = url.replace('postgresql://', 'postgresql+psycopg://', 1)
engine = create_engine(url, connect_args={'check_same_thread': False, 'timeout': 30} if url.startswith('sqlite') else {}, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

class CareSession(Base):
    __tablename__ = 'care_sessions'
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    state: Mapped[dict] = mapped_column(JSON)

class Credential(Base):
    __tablename__ = 'credentials'
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey('care_sessions.id'))
    role: Mapped[str] = mapped_column(String(20))
    expires_at: Mapped[int | None] = mapped_column(Integer, nullable=True)

def init_db():
    Base.metadata.create_all(engine)

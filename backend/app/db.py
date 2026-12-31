from contextlib import contextmanager
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from .config import settings

engine = create_engine(settings().database_url, pool_pre_ping=True, pool_recycle=1800, pool_size=10, max_overflow=10)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope():
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def advisory_lock(name: str):
    """A PostgreSQL advisory lock held on its own connection for the whole block (yields False when another process holds it).
    Unlike pg_try_advisory_xact_lock it is not released by a commit or rollback in the middle of the work."""
    from sqlalchemy import text
    with engine.connect() as c:
        got = c.execute(text("select pg_try_advisory_lock(hashtext(:k))"), {"k": name}).scalar()
        c.commit()
        try:
            yield bool(got)
        finally:
            if got:
                c.execute(text("select pg_advisory_unlock(hashtext(:k))"), {"k": name})
                c.commit()

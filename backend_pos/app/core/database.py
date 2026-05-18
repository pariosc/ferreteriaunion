from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from app.core.config import settings

_timezone_url = settings.DATABASE_URL.rstrip('/')
if '?' in _timezone_url:
    _timezone_url += '&options=-c%20timezone%3DUTC'
else:
    _timezone_url += '?options=-c%20timezone%3DUTC'

engine = create_engine(
    _timezone_url,
    pool_pre_ping=True,
    pool_timeout=10,
    connect_args={"connect_timeout": 5},
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
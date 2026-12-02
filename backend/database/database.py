import os
from pathlib import Path
from urllib.parse import quote_plus

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from config.settings import (
    DB_HOST,
    DB_PORT,
    DB_NAME,
    DB_USER,
    DB_PASSWORD,
)

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_LOCAL_SQLITE = f"sqlite:///{(BACKEND_DIR / 'local_epra.db').as_posix()}"

ENV_DATABASE_URL = os.getenv("DATABASE_URL")

if ENV_DATABASE_URL:
    DATABASE_URL = ENV_DATABASE_URL
elif DB_HOST and DB_USER and DB_NAME and DB_PASSWORD is not None:
    DATABASE_PASSWORD = quote_plus(DB_PASSWORD)
    port_part = f":{DB_PORT}" if DB_PORT else ""
    DATABASE_URL = (
        f"mysql+pymysql://{DB_USER}:{DATABASE_PASSWORD}@{DB_HOST}{port_part}/{DB_NAME}"
    )
else:
    DATABASE_URL = DEFAULT_LOCAL_SQLITE

connect_args = (
    {"check_same_thread": False}
    if DATABASE_URL.startswith("sqlite")
    else {"ssl": {}}
)

engine = create_engine(
    DATABASE_URL,
    echo=False,
    connect_args=connect_args,
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

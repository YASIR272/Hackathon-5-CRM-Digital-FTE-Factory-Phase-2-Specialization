"""Database connection configuration."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from config import settings

# Prefer an explicit DATABASE_URL (k8s/staging/prod); fall back to the
# discrete postgres_* settings for local bare-metal dev runs.
DATABASE_URL = settings.database_url or (
    f"postgresql://{settings.postgres_user}:{settings.postgres_password}"
    f"@{settings.postgres_host}:{settings.postgres_port}/{settings.postgres_db}"
)

engine = create_engine(DATABASE_URL, echo=False)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

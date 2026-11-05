from sqlalchemy.pool import StaticPool
from sqlmodel import create_engine

from src.hospital import database

# Replace the engine before the app/routes/tests import it. The existing seed
# and reset fixtures now use only this shared, in-memory SQLite database.
database.engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
)

# tests/conftest.py
from sqlalchemy.pool import StaticPool
from sqlmodel import create_engine

import src.hospital.database
import src.hospital.database.database as db_module

# One shared in-memory engine for the whole test session.
new_engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
)

# Patch BOTH modules:
#   - db_module.engine             → what seed_db() / drop_db() actually read
#   - src.hospital.database.engine → what routes and tests get via `from ... import engine`
db_module.engine = new_engine
src.hospital.database.engine = new_engine
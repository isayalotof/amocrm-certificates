import os

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ.setdefault("ADMIN_PASSWORD", "test-password")
os.environ.setdefault("ADMIN_USERNAME", "admin")


@pytest.fixture
def db():
    from app.db.engine import Database

    database = Database("sqlite://")
    database.create_tables()
    yield database
    database.dispose()

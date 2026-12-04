import os
from collections.abc import Iterator

# La configuración debe fijarse ANTES de importar la app: el engine se crea al importar.
os.environ.setdefault("JWT_SECRET", "test-only-secret-0123456789abcdef0123456789")
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

_base_url = make_url(
    os.environ.get("DATABASE_URL", "postgresql+psycopg://qa:qa_dev_pass@localhost:5432/qa_platform")
)
_test_db_name = f"{_base_url.database}_test"
_test_url = _base_url.set(database=_test_db_name)


def _ensure_test_database() -> None:
    admin = create_engine(_base_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": _test_db_name}
        )
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{_test_db_name}"'))
    admin.dispose()


_ensure_test_database()
os.environ["DATABASE_URL"] = _test_url.render_as_string(hide_password=False)

import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from alembic import command  # noqa: E402
from app.core.throttle import get_login_throttle  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _migrated_database() -> Iterator[None]:
    """Los tests corren sobre el esquema real: si la migración falla, los tests lo detectan."""
    config = Config("alembic.ini")
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    yield


@pytest.fixture(autouse=True)
def _clean_tables() -> Iterator[None]:
    yield
    get_login_throttle().clear()  # los intentos fallidos de un test no bloquean al siguiente
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE import_batches, job_runs, report_runs, evaluations, interactions, "
                "agents, rubrics, rubric_uploads, users, campaigns, staff_users "
                "RESTART IDENTITY CASCADE"
            )
        )


@pytest.fixture
def db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)

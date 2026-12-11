from datetime import datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.clock import TAIPEI
from app.core.config import get_settings
from app.db.session import get_engine, get_session
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parents[1]
USER = (24.1477, 120.6736)  # (lat, lon)
MONDAY = datetime(2026, 12, 7, 18, 0, tzinfo=TAIPEI)


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


@pytest.fixture(scope="session")
def db_engine():
    """Test database migrated to head. Skips when TEST_DATABASE_URL is not set."""
    url = get_settings().test_database_url
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.attributes["url"] = url
    command.upgrade(cfg, "head")
    yield get_engine(url)


@pytest.fixture
def db_session(db_engine):
    """One transaction per test, rolled back at the end. Code under test may
    call session.commit(); it only releases a savepoint."""
    with db_engine.connect() as conn:
        trans = conn.begin()
        session = Session(bind=conn, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            session.close()
            trans.rollback()


@pytest.fixture
def client_with_db(db_session):
    """TestClient whose requests use db_session, so they see uncommitted test data."""
    app = create_app()
    app.dependency_overrides[get_session] = lambda: db_session
    with TestClient(app) as c:
        yield c


@pytest.fixture
def add_stop(db_session):
    def _add(source_index, dlat=0.001, level="exact", source="local", slots=(), with_geom=True,
             car_licence="KED-0001"):
        """Insert a stop dlat degrees north of USER (0.001 deg ~ 111 m). slots: (day_index, kind, start, end)."""
        geom = "ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)" if with_geom else "NULL"
        stop_id = db_session.execute(
            text("INSERT INTO collection_stops (source_index, area, village, caption, task_type, car_licence, "
                 f"geom, geocode_source, geocode_level) VALUES (:si, '西區', '測試里', :cap, 'general', :car, "
                 f"{geom}, :src, :lvl) RETURNING id"),
            {"si": source_index, "cap": f"臺中市西區測試路{source_index}號", "lat": USER[0] + dlat, "lon": USER[1],
             "car": car_licence, "src": source if with_geom else None, "lvl": level if with_geom else None},
        ).scalar_one()
        for day_index, kind, start, end in slots:
            db_session.execute(
                text("INSERT INTO collection_schedules (stop_id, day_index, kind, start_time, end_time) "
                     "VALUES (:id, :d, :k, :s, :e)"),
                {"id": stop_id, "d": day_index, "k": kind, "s": start, "e": end},
            )
        return stop_id

    return _add


@pytest.fixture
def add_arrival(db_session):
    def _add(stop_id, service_date, arrived_at, evidence_at=None, car="KED-0001", early_pass_at=None):
        """Insert one stop_arrivals row; evidence_at defaults to arrived_at."""
        db_session.execute(
            text("INSERT INTO stop_arrivals (stop_id, car, service_date, arrived_at, method, evidence_at, "
                 "early_pass_at) VALUES (:sid, :car, :d, :a, 'interpolated', :e, :early)"),
            {"sid": stop_id, "car": car, "d": service_date, "a": arrived_at, "e": evidence_at or arrived_at,
             "early": early_pass_at},
        )

    return _add


@pytest.fixture
def add_ping(db_session):
    def _add(car, dlat, at, dlon=0.0):
        """Insert one historical GPS ping dlat/dlon degrees from USER at time `at`."""
        db_session.execute(
            text("INSERT INTO vehicle_observations (car, observed_at, collected_at, geom, source, raw) "
                 "VALUES (:car, :at, :at, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326), 'historical', '{}')"),
            {"car": car, "at": at, "lat": USER[0] + dlat, "lon": USER[1] + dlon},
        )

    return _add

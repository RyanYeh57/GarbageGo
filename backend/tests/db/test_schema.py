import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import inspect, text


def test_tables_exist(db_engine):
    names = set(inspect(db_engine).get_table_names())
    assert {"collection_stops", "collection_schedules", "vehicle_observations", "stop_arrivals"} <= names


def test_observation_unique_car_time(db_session):
    sql = text("INSERT INTO vehicle_observations (car, observed_at, collected_at, geom, source, raw) "
               "VALUES ('KED-1385', '2026-11-03 19:39:53+08', now(), ST_SetSRID(ST_MakePoint(120.5, 24.2), 4326), 'api', '{}') "
               "ON CONFLICT (car, observed_at) DO NOTHING")
    db_session.execute(sql)
    db_session.execute(sql)
    assert db_session.execute(text("SELECT count(*) FROM vehicle_observations")).scalar() == 1


def test_stop_geom_nullable(db_session):
    db_session.execute(text("INSERT INTO collection_stops (source_index, area, village, caption, task_type, car_licence) "
                            "VALUES (0, '中區', '中華里', '中華路一段143號', '沿街', '312-UX')"))
    assert db_session.execute(text("SELECT geom IS NULL FROM collection_stops")).scalar() is True


def test_stop_arrivals_has_evidence_at(db_engine):
    columns = {c["name"]: c for c in inspect(db_engine).get_columns("stop_arrivals")}
    assert "evidence_at" in columns
    assert columns["evidence_at"]["nullable"] is False


def test_stop_arrivals_has_early_pass_at(db_engine):
    columns = {c["name"]: c for c in inspect(db_engine).get_columns("stop_arrivals")}
    assert "early_pass_at" in columns
    assert columns["early_pass_at"]["nullable"] is True


def _migration(filename):
    """Load a migration module by file name (the names start with a digit, so no plain import)."""
    path = Path(__file__).resolve().parents[2] / "app" / "db" / "migrations" / "versions" / filename
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_0002_upgrade_fills_existing_rows(db_session, add_stop):
    # Back to the 0001 shape with one arrival already stored, then run 0002 inside the test transaction.
    sid = add_stop(1)
    conn = db_session.connection()
    conn.execute(text("ALTER TABLE stop_arrivals DROP COLUMN evidence_at"))
    conn.execute(text("INSERT INTO stop_arrivals (stop_id, car, service_date, arrived_at, method) "
                      "VALUES (:sid, 'KED-0001', '2026-10-05', '2026-10-05 19:03+08', 'interpolated')"), {"sid": sid})
    with Operations.context(MigrationContext.configure(conn)):
        _migration("0002_stop_arrivals_evidence.py").upgrade()
    assert conn.execute(text("SELECT evidence_at = arrived_at FROM stop_arrivals")).scalar_one() is True
    assert conn.execute(text("SELECT is_nullable FROM information_schema.columns "
                             "WHERE table_name = 'stop_arrivals' AND column_name = 'evidence_at'")).scalar_one() == "NO"


def test_stop_arrivals_indexed_by_day_and_car(db_engine):
    indexes = {i["name"]: i["column_names"] for i in inspect(db_engine).get_indexes("stop_arrivals")}
    assert indexes.get("ix_stop_arrivals_service_date_car") == ["service_date", "car"]

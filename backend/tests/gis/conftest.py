from datetime import datetime

import pytest
from sqlalchemy import text

from app.core.clock import TAIPEI

USER = (24.1477, 120.6736)  # (lat, lon)
MONDAY = datetime(2026, 12, 7, 18, 0, tzinfo=TAIPEI)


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

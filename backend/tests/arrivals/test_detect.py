import math

import pytest

from app.modules.arrivals.detect import Fix, first_pass, to_xy

STOP = (0.0, 0.0)
WIN = (0.0, 7200.0)
KW = dict(radius_m=100.0, max_gap_s=16 * 60, pass_sep_s=10 * 60)


def fix(t, x, y, lag=150):
    return Fix(t=t, x=x, y=y, known_at=t + lag)


def test_point_inside_radius():
    p = first_pass([fix(1000, 500, 500), fix(1600, 30, 0), fix(2200, 600, 600)], STOP, WIN, **KW)
    # segment 1000->1600 already enters the radius before the fix at 1600 (it ends at (30, 0))
    assert p is not None and p.method == "gps_segment"
    assert p.min_dist_m == pytest.approx(30, abs=1e-6)


def test_isolated_point_counts_as_gps_point():
    # neighbours are > 16 min away, so no segments; the fix itself is inside the radius
    p = first_pass([fix(0, 900, 0), fix(1200, 30, 0), fix(2400, 900, 0)], STOP, WIN, **KW)
    assert p.method == "gps_point"
    assert p.arrived_at == 1200
    assert p.evidence_at == 1200 + 150
    assert p.n_passes == 1


def test_segment_entry_time_is_where_it_enters_not_closest_point():
    # straight line from (-300, 0) at t=1000 to (300, 0) at t=1600: enters r=100 at x=-100 -> t=1200
    p = first_pass([fix(1000, -300, 0), fix(1600, 300, 0)], STOP, WIN, **KW)
    assert p.method == "gps_segment"
    assert p.arrived_at == pytest.approx(1200)
    assert p.evidence_at == 1600 + 150  # known only once the end fix arrives
    assert p.min_dist_m == pytest.approx(0, abs=1e-6)


def test_gap_longer_than_max_is_not_interpolated():
    assert first_pass([fix(1000, -300, 0), fix(1000 + 20 * 60, 300, 0)], STOP, WIN, **KW) is None


def test_two_passes_takes_first_and_counts_both():
    track = [fix(1000, -300, 50), fix(1300, 300, 50),          # pass 1, closest 50 m
             fix(1600, 2000, 0), fix(2500, 2000, 0),            # away for > 10 min
             fix(2800, 300, 10), fix(3100, -300, 10)]           # pass 2, closest 10 m
    p = first_pass(track, STOP, WIN, **KW)
    assert p.n_passes == 2
    assert p.arrived_at < 1300
    assert p.min_dist_m == pytest.approx(10, abs=1e-6)


def test_short_exit_is_same_pass():
    track = [fix(1000, -300, 0), fix(1300, 300, 0), fix(1500, 300, 0), fix(1700, -300, 0)]
    assert first_pass(track, STOP, WIN, **KW).n_passes == 1


def test_entry_outside_window_is_ignored():
    p = first_pass([fix(1000, -300, 0), fix(1600, 300, 0)], STOP, (2000.0, 7200.0), **KW)
    assert p is None


def test_inside_at_window_start_is_clipped_to_window_start():
    p = first_pass([fix(1000, -300, 0), fix(1600, 300, 0)], STOP, (1300.0, 7200.0), **KW)
    assert p.arrived_at == pytest.approx(1300)
    assert p.method == "gps_segment"


def test_never_within_radius():
    assert first_pass([fix(1000, 500, 0), fix(1600, 500, 300)], STOP, WIN, **KW) is None


def test_empty_track():
    assert first_pass([], STOP, WIN, **KW) is None


def test_to_xy_distance_is_metres():
    x0, y0 = to_xy(120.68, 24.15)
    x1, y1 = to_xy(120.68, 24.15 + 0.001)  # ~110.6 m north
    assert math.hypot(x1 - x0, y1 - y0) == pytest.approx(110.6, abs=1)

from app.modules.arrivals.assign import Assignment, choose_car, route_trucks


def test_plate_kept_when_seen_on_half_the_days():
    assert choose_car("P", "R", plate_days=3, route_days=5, window_days=5, share_min=0.5) == Assignment("P", "plate", 3)


def test_route_truck_when_plate_is_missing():
    assert choose_car("P", "R", plate_days=0, route_days=4, window_days=5, share_min=0.5) == Assignment("R", "route", 4)


def test_plate_kept_when_route_truck_is_not_seen_more():
    assert choose_car("P", "R", plate_days=1, route_days=1, window_days=5, share_min=0.5) == Assignment("P", "plate", 1)


def test_no_history_uses_plate():
    assert choose_car("P", "R", plate_days=0, route_days=0, window_days=0, share_min=0.5) == Assignment("P", "plate", 0)


def test_no_route_truck_uses_plate():
    assert choose_car("P", None, plate_days=0, route_days=0, window_days=5, share_min=0.5) == Assignment("P", "plate", 0)


def test_route_truck_same_as_plate_is_plate():
    assert choose_car("P", "P", plate_days=1, route_days=1, window_days=5, share_min=0.5) == Assignment("P", "plate", 1)


def test_route_trucks_picks_most_stop_days_tie_smaller_id():
    counts = {("P", 2, "A"): 10, ("P", 2, "B"): 30, ("P", 2, "C"): 30, ("Q", 4, "A"): 5}
    assert route_trucks(counts) == {("P", 2): "B", ("Q", 4): "A"}
